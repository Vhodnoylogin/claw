"""Build two SE scenarios to check an upgrade in separate disposable profiles."""
import argparse
import json
from pathlib import Path
import re

from autotest_geometry import read, require
from gravity_player import FIXTURE, checks, scenario


def checkpoint(load=False):
    action = "load_game" if load else "save_game"
    request = dict(action=action, scope="owned-disposable-profile", saveTag="claw-cross-versions")
    cell = "0x00032AE7"  # QASmoke
    fields = {"lifecycle.worldReady": True, "lifecycle.pidChanged": False, "lifecycle.generationChanged": True,
              "lifecycle.oldReferenceTagsInvalidated": True, "lifecycle.destinationCell.formId": cell} if load else {
        "save.completed": True, "save.ownedByAttempt": True, "save.cell.formId": cell}
    return {"name": action, "tool": "platform", "timeout": 120 if load else 60,
            "args": dict(operation="input.perform", request=request), "assert": checks(fields)}


def upgrade(reference, catalog, pair=None):
    """Create a bound 0.14.0 human or load that human with 0.15.0 without re-binding."""
    plan = scenario("both", reference, catalog)
    steps = plan["steps"]
    by_name = {step["name"]: step for step in steps}
    cast = steps.index(by_name["cast-vanilla-beast-form-once"])
    inputs = [step for step in steps[:cast] if step["name"].startswith("source check ")]
    require(len(inputs) == 2, "Expected two controlled human morphs")

    def observe(prefix):
        rows = [by_name[key] for key in ("world", "race", "human", "family")] + inputs
        return [dict(row, name=prefix + row["name"]) for row in rows]

    if pair is None:
        # The QASmoke spawn faces a dynamic reference. Turn only after saving, on this disposable player.
        turn = {"name": "turn-after-checkpoint", "tool": "papyrus", "timeout": 15,
                "args": {"action": "call", "script": "ObjectReference", "function": "SetAngle",
                         "self": {"form": "0x00000014"}, "args": [0.0, 0.0, 180.0], "timeoutMs": 6000},
                "assert": checks({"called": True})}
        heading = {**turn, "name": "check-exit-heading",
                   "args": {**turn["args"], "function": "GetAngleZ", "args": []},
                   "assert": checks({"called": True, "returned": 180.0})}
        require(steps[-1]["name"] == "verify-ordinary-first-person-camera" and
                steps[-2]["name"] == "restore-ordinary-first-person-before-quit", "Unexpected exit sequence")
        plan.update(name="CLAW 014 source save " + reference["sex"],
                    steps=steps[:cast] + [checkpoint()] + observe("saved ") + [steps[-2], turn, heading, steps[-1]])
        return plan

    require(isinstance(pair, dict) and set(pair) == set(FIXTURE)
            and isinstance(pair["saveStem"], str) and re.fullmatch(r"Autotest_[0-9A-Za-z_]{1,140}", pair["saveStem"])
            and all(isinstance(pair[key], str) and re.fullmatch("[a-f0-9]{64}", pair[key])
                    for key in ("essSha256", "skseSha256"))
            and all(pair[key] != FIXTURE[key] for key in FIXTURE), "Expected a new owned ESS and SKSE pair")
    # Change only the two test inputs. A successful reload must restore both without reapplying them.
    clear = []
    for row in inputs:
        old = by_name["clear " + row["args"]["args"][1]]
        require(old["args"]["args"] == row["args"]["args"], "Different source key")
        clear.extend([dict(old, name="discard " + old["name"]),
                      {**row, "name": "absent " + row["name"], "assert": checks({"called": True, "returned": 0.})}])
    plan.update(name="CLAW 014 to 015 transfer " + reference["sex"], fixture=dict(pair),
                steps=observe("import ") + [checkpoint()] + clear + [checkpoint(True)]
                + observe("reload ") + steps[cast:])
    return plan


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pair", type=Path, help="Use a verified 0.14.0 save pin for the 0.15.0 scenario")
    args = parser.parse_args()
    pin = read(args.pair) if args.pair else None
    require(not args.pair or pin is not None, "Missing save pin")
    result = upgrade(read(args.reference), read(args.catalog), pin)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
