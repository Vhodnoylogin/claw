"""Verify a diagnostic visibility intervention on a loaded VR body.

This is a predicate on readbacks. A changed visibility flag alone says nothing
about pixels submitted to either eye.
"""
HIDDEN = frozenset("""head mouth eyes fur_face furfaceblend scalpfurblend
fur_shoulders_clawhead fur_chest_clawhead fur_belly_clawhead fur_back_clawhead
chestblend_clawhead""".split())
VISIBLE = frozenset("""body_clawchest body claws fur_arms fur_tailtip fur_shoulders
fur_chest fur_belly fur_back chestblend""".split())


def one(items, label):
    if len(items) != 1:
        raise ValueError("Expected exactly one " + label)
    return items[0]


def check_mask(raw, suppressed, pid):
    """Use the slot's current clone, never assume its ordinal or infer it from the ARMA name."""
    extra = {key.casefold() for key in suppressed}
    if not extra <= VISIBLE or len(extra) != len(suppressed):
        raise ValueError("Invalid diagnostic group")
    if (type(pid) is not int or pid <= 0 or raw.get("status") != "ready" or raw.get("pid") != pid
            or raw.get("schema") != "claw-vr-model-topology/8"):
        raise ValueError("Missing owned topology")
    s = raw["sample"]
    if (s["actor"], s["base"], s["race"], s["sex"], s["cameraStateId"], s["cell"]) != (
            20, 7, 0xCDD84, 1, 9, 0x32AE7):
        raise ValueError("Unexpected player, camera or cell")
    third, first = (s["views"][view] for view in ("thirdPerson", "firstPerson"))
    if (not third["available"] or not first["available"] or
            any(x["slot"] == 2 for x in third["buffered"] + first["active"] + first["buffered"])):
        raise ValueError("Ambiguous body views")
    slot = one([v for v in third["active"] if v["slot"] == 2], "active Body32")
    if (slot["addon"], slot["item"]) != (0xCDD87, 0xCDD86):
        raise ValueError("Unexpected equipment")
    mesh = one([r for r in s["distinctRoots"] if r["id"] == slot["clone"]], "body clone")
    surfaces = mesh["geometryDetails"]
    flags = {r["name"].casefold(): r["appCulled"] for r in surfaces}
    if (mesh["geometryDetailsComplete"] is not True or mesh["appCull"]["effective"] is not False
            or len(flags) != len(surfaces) or len(flags) != mesh["geometries"]
            or flags.keys() != VISIBLE | HIDDEN):
        raise ValueError("Incomplete or ineligible body")
    if any(value is not (name in HIDDEN | extra) for name, value in flags.items()):
        raise ValueError("Unexpected visibility")
    return sorted(VISIBLE - extra)


def check_series(record, suppressed):
    """Require the same player on both sides of both capture series."""
    observations = record["measurements"]
    pid = record["game"]["pid"]
    previous = None
    for view in ("neutral", "downward"):
        for when in ("before", "after"):
            raw = observations[f"{view}-{when}-series-topology-raw"]
            visible = check_mask(raw, suppressed, pid)
            sample = raw["sample"]
            identity = (raw["epoch"], sample["runtimeHandle"])
            if (any(type(value) is not int for value in (
                    *identity, raw["nonce"], sample["qpcBegin"], sample["qpcEnd"])) or
                    not sample["qpcBegin"] < sample["qpcEnd"] or
                    previous and (identity != previous[0] or raw["nonce"] <= previous[1]
                                  or sample["qpcBegin"] <= previous[2])):
                raise ValueError("Stale or discontinuous capture")
            previous = identity, raw["nonce"], sample["qpcEnd"]
    return visible


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lifecycle', type=Path)
    parser.add_argument('--hide', nargs='+', default=[])
    options = parser.parse_args()
    record = json.loads(options.lifecycle.read_bytes())
    print(json.dumps(dict(visible=check_series(record, options.hide),
                          scope='attached mask only, no optical verdict')))
