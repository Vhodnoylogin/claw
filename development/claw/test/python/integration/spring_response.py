"""Exercise vertical response of a matched pair of MorphBench-checked CLAW XMLs."""
import argparse
from pathlib import Path
from subprocess import run
from xml.etree import ElementTree as ET

import numpy as np

from autotest_geometry import digest, read, require
from gravity_evidence import check_route, compare_motion

RATES = (60, 90, 120)
REPLAY = Path(__file__).resolve().parents[2] / "resources/physics/spring-015.json"


def model(reference, installed):
    check_route(reference)
    physics = reference["physics"]
    path = installed / physics["file"]
    require(digest(path) == physics["sha256"] and not reference["zero"], "Wrong XML")
    rig = ET.parse(path)
    config = {}
    for bone in rig.findall("bone"):
        config[bone.get("name")] = (float(bone.findtext("mass")), float(bone.findtext("linearDamping", 0)))
    nodes = list(config)
    links = []
    for c in rig.findall("generic-constraint"):
        a, b = (nodes.index(c.get(side)) for side in ("bodyA", "bodyB"))
        links.append((a, b, *(float(c.find(k).get("z")) for k in
                              ("linearLowerLimit", "linearUpperLimit", "linearStiffness", "linearDamping"))))
    return config, links


def measured(report):
    """Replay the player-scaled terms observed by the FSMP extension."""
    tuning = report["evidence"]["tuning"]
    bodies = {name: (mass or 0., damping) for name, mass, damping, _ in tuning["bodies"]}
    require(len(bodies) == len(tuning["bodies"]), "Duplicate live body")
    nodes = list(bodies)
    links = [(nodes.index(a), nodes.index(b), low[2], high[2], stiffness[2], report["jointDampingZ"])
             for a, b, low, high, stiffness, _ in tuning["springs"]]
    return bodies, links


def response(exe, hz, bodies, links):
    rows = [(hz, len(bodies), len(links)), *bodies.values(), *links]
    data = "".join(" ".join(map(str, row)) + "\n" for row in rows)
    sim = run([exe], input=data, capture_output=True, text=True, check=True, timeout=20)
    z = np.array([line.split() for line in sim.stdout.splitlines()], dtype=float)
    names = [n for n, (mass, _) in bodies.items() if mass]
    require(z.shape == (6 * hz, len(names)) and np.isfinite(z).all(), "Incomplete Bullet trace")
    return dict(zip(names, z.T, strict=True))


def compare(exe, hz, before, after):
    bodies, old = before
    require(list(bodies.items()) == list(after[0].items()) and old and len(old) == len(after[1])
            and all(a[:-1] == b[:-1] and a[-1] == .65 and b[-1] == .8
            for a, b in zip(old, after[1], strict=True)), "Expected only a damping change")
    first = response(exe, hz, *before)
    last = response(exe, hz, *after)
    for name, x in first.items():
        y = last[name]
        require(max(x[-1], y[-1]) < -.01 and abs(y[-1] - x[-1]) < .001, f"Rest pose drift on {name}")
        overshoot = lambda z: float(z[-1] - min(z))
        speed = lambda z: float(np.max(np.abs(np.diff(z))) * hz)
        peak, reduced = speed(x), speed(y)
        before_over, after_over = overshoot(x), overshoot(y)
        require(0.7 * peak < reduced < peak and after_over < before_over,
                f"Expected gentler response without suppressing motion on {name}")
        yield dict(name=name, hz=hz, rest=float(y[-1]), drift=float(abs(x[-1] - y[-1])),
                   peakBefore=peak, peakAfter=reduced, overBefore=before_over, overAfter=after_over)


def replay(probe, fixture):
    """Repeat the isolated step using the two saved sets of player-scaled parameters."""
    profiles = fixture["profiles"]
    require(profiles.keys() == {"male", "female"}, "Missing test body")
    for sex, profile in profiles.items():
        before, after = (measured(dict(profile, jointDampingZ=profile["records"][key]["jointDampingZ"]))
                         for key in ("reference", "candidate"))
        rows = [row for rate in RATES for row in compare(probe, rate, before, after)]
        require(len(rows) == (12 if sex == "female" else 3), "Missing spring response")
        drops = [100 * (1 - row["peakAfter"] / row["peakBefore"]) for row in rows]
        require(np.allclose([min(drops), max(drops)], profile["peakSpeedDropPct"], atol=.001, rtol=0),
                "Player-scaled response changed")
        yield from (dict(row, sex=sex) for row in rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("--replay", action="store_true", help="Use the bundled 0.15.0 solver controls")
    parser.add_argument("before", type=Path, nargs="?", help="0.14.0 damping reference or game report")
    parser.add_argument("after", type=Path, nargs="?", help="0.15.0 damping reference or game report")
    parser.add_argument("old_install", type=Path, nargs="?")
    parser.add_argument("new_install", type=Path, nargs="?")
    args = parser.parse_args()
    if args.replay:
        if args.before:
            parser.error("The bundled replay takes no other inputs")
        for row in replay(args.probe, read(REPLAY)):
            print(row)
        raise SystemExit(0)
    if not args.after:
        parser.error("Pass both reports or use --replay")
    before, after = read(args.before), read(args.after)
    if args.new_install:
        prior, current = model(before, args.old_install), model(after, args.new_install)
    elif args.old_install:
        parser.error("Pass both installation paths for XML inputs or neither for paired solver reports")
    else:
        compare_motion(after, before, damping=True)
        prior, current = measured(before), measured(after)
    for rate in RATES:
        for row in compare(args.probe, rate, prior, current):
            print(row)
