"""Replay a sudden stop on each installed XML axis with the FSMP 60 Hz step cap."""
import argparse
import json
from math import ceil
from pathlib import Path
from subprocess import run
from xml.etree import ElementTree as ET

import numpy as np

from autotest_geometry import digest, read, require
from spring_response import response


PINS = Path(__file__).resolve().parents[3] / "src/cpp/stock-fsmp/ROUTE-PINS.json"
RATES = (30, 36, 40, 45, 50, 60, 72, 75, 90, 100, 120, 144, 165, 200, 240)
SPEEDS = (-8., -4., -1.25, 1.25, 4., 8.)


def model(path, axis):
    rig = ET.parse(path)
    bodies = {b.get("name"): (float(b.findtext("mass")), float(b.findtext("linearDamping", 0)))
              for b in rig.findall("bone")}
    names = list(bodies)
    links = []
    for c in rig.findall("generic-constraint"):
        a, b = (names.index(c.get(k)) for k in ("bodyA", "bodyB"))
        links.append((a, b, *(float(c.find(k).get(axis)) for k in
                              ("linearLowerLimit", "linearUpperLimit", "linearStiffness", "linearDamping"))))
    return bodies, links


def stop(probe, rate, velocity, rig):
    bodies, links = rig
    names = [name for name, (mass, _) in bodies.items() if mass]
    rows = [(velocity,), (rate, len(bodies), len(links)), *bodies.values(), *links]
    data = "".join(" ".join(map(str, row)) + "\n" for row in rows)
    result = run([probe, "--stop"], input=data, capture_output=True, text=True, check=True, timeout=20)
    values = np.fromstring(result.stdout, sep=" ").reshape(rate * 6, -1)
    require(values.shape[1] == len(names) and np.isfinite(values).all(), "Bad Bullet output")
    for name, trace in zip(names, values.T, strict=True):
        distance = abs(trace)
        tail = distance[ceil(rate * .25) - 1:]
        require(distance[-1] < .00001 and distance.max() > .002, "No excursion or no return")
        yield name, (distance.max(), tail.max(), np.linalg.norm(tail),
                     (np.nonzero(distance > .002)[0][-1] + 1) / rate)


def compare(probe, source, target):
    previous, current = (model(path, "z") for path in (source, target))
    require(previous == current, "Vertical spring, mass or body drag changed")
    for hz in (60, 90, 120):
        a, b = (response(probe, hz, *rig) for rig in (previous, current))
        require(all(np.array_equal(a[k], b[k]) for k in a), "Vertical trajectory changed")
    ratios = {}
    for axis in "xy":
        old, new = (model(path, axis) for path in (source, target))
        for hz in RATES:
            for velocity in SPEEDS:
                before, after = (dict(stop(probe, hz, velocity, rig)) for rig in (old, new))
                require(before.keys() == after.keys(), "Body set changed")
                for name in before:
                    ratio = np.divide(after[name], before[name])
                    require(.75 <= ratio[0] <= 1 and max(ratio[1:3]) < 1 and ratio[3] <= 1,
                            f"Stop regression {name} {axis} {hz} {velocity}: {ratio}")
                    ratios.setdefault(name, []).append(ratio)
    for name, rows in ratios.items():
        peak, tail, energy, time = np.array(rows).T
        yield dict(node=name, comparisons=len(rows), minPeakRatio=round(float(min(peak)), 5),
                   maxPeakRatio=round(float(max(peak)), 5), maxTailPeakRatio=round(float(max(tail)), 5),
                   maxTailNormRatio=round(float(max(energy)), 5), maxLastExcursionRatio=round(float(max(time)), 5))


def report(probe, before, after):
    routes = {p["dampedXml"]: p["settledXml"] for p in read(PINS) if "settledXml" in p}
    paths = lambda root: {p.relative_to(root) for p in (root / "40 Motion").rglob("*.xml")}
    require(paths(before) == paths(after) and len(paths(before)) == 4, "Incomplete profiles")
    results = {}
    for name in sorted(paths(before)):
        old, new = before / name, after / name
        require(routes.pop(digest(old), None) == digest(new), "Wrong XML pair")
        results[name.parts[1]] = list(compare(probe, old, new))
    require(not routes, "Missing XML pair")
    return dict(renderHz=RATES, speedGUPerSecond=SPEEDS, substepCapSeconds=1 / 60, tailStartSeconds=.25,
                excursionThresholdGU=.002, verticalReplayHz=[60, 90, 120], results=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("probe", "before", "after"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    print(json.dumps(report(args.probe, args.before, args.after), indent=2))
