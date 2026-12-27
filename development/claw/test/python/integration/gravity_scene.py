"""Generate the observation block for an already transformed, owned SE player."""
import argparse
import json
from math import isfinite
from pathlib import Path

from autotest_geometry import read, require, step

ROUNDS = 12


def trait_steps(profile):
    """Keep missing pre-transformation traits distinct from zero for the paired preview."""
    sources = sorted({rule["source"] for rule in profile["rules"] if rule["source"].startswith("$human.")})
    for name in sources:
        for method in ("HasHumanTrait", "GetHumanTrait"):
            yield {"name": f"{method} {name}", "tool": "papyrus", "timeout": 15,
                   "args": {"action": "call", "script": "CLAWDistributionNative", "function": method,
                            "args": [{"form": "0x00000014"}, name], "timeoutMs": 6000},
                   "assert": [{"path": "called", "equals": True}]}


def effective(reference, label):
    names = sorted({m for ref in reference["surfaces"].values() for m in ref["deltas"]})
    require(0 < len(names) <= 32, "Expected at most 32 effective TRI channels")
    return {"name": f"CLAW effective {label}", "tool": "inspect", "timeout": 20,
            "args": {"kind": "world_observer", "refs": ["0x00000014"], "actors": True,
                     "skee": {"refs": ["0x00000014"], "morphs": names}},
            "assert": [{"path": "refs.0.actor.race", "equals": "0x000CDD84"},
                       {"path": "refs.0.actor.sex", "equals": int(reference["sex"] == "female")},
                       {"path": "refs.0.loaded3D", "equals": True},
                       {"path": "skee.0.status", "equals": "available"}]}


def solver_sample(label, version="1.0.0"):
    require(version in ("1.0.0", "1.0.1"), "Unsupported FSMP observer")
    return {"name": label, "tool": "test-extension", "timeout": 20,
            "args": {"extension": "autotest.fsmp", "version": version, "operation": "sample",
                     "request": {"targetFormId": 20}},
            "assert": [{"path": "result.actor.form", "equals": 20},
                       {"path": "result.fsmp.ready", "equals": True}]}


def solver_watch(days, version="1.0.0"):
    """Keep observing FSMP while the fixture clock advances between two groups of poses."""
    for i, day in enumerate(days):
        require(type(day) in (float, int) and isfinite(day) and day > (days[i - 1] if i else 0),
                "Expected increasing GameDaysPassed values")
        yield {"name": "game-clock-late-wolf" if i == len(days) - 1 else f"game-clock-read {i}",
               "tool": "papyrus", "poll": True, "guardWorld": True, "timeout": 150,
               "args": {"action": "call", "script": "GlobalVariable", "function": "GetValue",
                        "self": {"form": "0x00000039"}, "args": [], "timeoutMs": 6000},
               "assert": [{"path": "called", "equals": True}, {"path": "returned", "min": day}]}
        yield solver_sample(f"FSMP continuity {i}", version)


def observation_steps(reference, rounds=ROUNDS, *, solver=None, names=None, checkpoints=(), solver_version="1.0.0"):
    require(type(rounds) is int and 1 <= rounds <= 40, "Invalid sample count")
    if solver is None:
        solver = bool(reference["enabled"])
    require(not checkpoints or (solver and rounds >= 2), "Clock checkpoints require two solver windows")
    yield step("CLAW inventory")
    yield effective(reference, "before")
    for i in range(rounds):
        if solver:
            if i == rounds // 2:
                yield from solver_watch(checkpoints, solver_version)
            yield solver_sample(f"CLAW solver {i}", solver_version)
        for name, ref in reference["surfaces"].items():
            parents = sorted({d["parent"] for driver, d in reference["drivers"].items() if driver in ref["groups"]})
            # Preserve the spelling returned by the inventory (BSFixedString may change case).
            target = (names or {}).get(name, name)
            require(target.casefold() == name.casefold(), "Inventory name mismatch")
            yield step(f"CLAW surface {name} {i}", shape=target, indices=ref["indices"], nodes=parents)
    yield effective(reference, "after")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--rounds", type=int, default=ROUNDS)
    parser.add_argument("--without-solver", dest="solver", action="store_false", default=None)
    parser.add_argument("--solver-version", choices=("1.0.0", "1.0.1"), default="1.0.0")
    parser.add_argument("--solver-checkpoints", type=float, nargs="+", default=(), metavar="DAY",
                        help="Poll these ascending GameDaysPassed values between the two observation windows")
    parser.add_argument("--names", type=Path, help="Inventory spelling by reference surface name")
    args = parser.parse_args()
    names = read(args.names) if args.names else None
    steps = observation_steps(read(args.reference), args.rounds, solver=args.solver, names=names,
                              checkpoints=args.solver_checkpoints, solver_version=args.solver_version)
    print(json.dumps(list(steps), indent=2))
