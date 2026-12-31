"""Observe actual EYS keys, then check the independent CLAW mapping in two worlds."""
import json
import math

from compatibility_016 import papyrus
from qualification_016 import require

PLAYER = {"form": "0x00000014"}
SOURCE = "LivingPhysique.Morphs"
PROVIDER = "LivingPhysique"
CLAW = "CLAWDistributionNative"
# From the shipped common morph-cbbe-limbs-tail matrix for CBBE and 3BA.
GAIN = {"Biceps": 0.22513025, "Triceps": 0.232760481}


def scenario(edition):
    if edition == "vr":
        from sex_dispatch import scenario as sex_case
        spec = sex_case("rc1ey", "female")
        prior, transform = spec["steps"][:14], spec["steps"][14:18]
    elif edition == "se":
        from turn_response import scenario as motion
        spec = motion()
        prior, transform = spec["steps"][:8], spec["steps"][17:19]
    else:
        raise ValueError(edition)
    require(prior[-1]["name"] in ("player sex", "female")
            and any(x["name"] == "cast-vanilla-beast-form-once" for x in transform), "Setup changed")
    spec["name"] = "CLAW with Earn Your Shape exercise and rollback " + edition
    steps = spec["steps"] = prior

    def call(label, script, fn, args=(), expect=None, subject=None, poll=False):
        item = papyrus(label, script, fn, list(args), subject,
                       {} if expect is None else {"returned": expect})
        item["timeout"] = 28
        if poll:
            item.update(guardWorld=True, poll=True)
        steps.append(item)

    def human(label, threshold):
        call(label + " settle", "LPReleaseRead", "Settle", [1.3], True)
        call(label + " tracked", PROVIDER, "HasStateFor", [PLAYER], True)
        call(label + " sex", "ActorBase", "GetSex", [], 1, "0x00000007")
        req = dict(quantity="body-morph-storage", actor=dict(reference=PLAYER["form"], base="0x00000007"),
                   morph="MuscleArms", key=SOURCE)
        steps.append({"name": label + " source", "tool": "platform", "timeout": 14, "poll": True,
                      "guardWorld": True, "args": dict(operation="world.read", request=req),
                      "assert": [dict(path="morph.value", **threshold)]})
        call(label + " secondary", "NiOverride", "GetBodyMorph", [PLAYER, "MuscleMoreArms_v2", SOURCE])
        call(label + " condition", PROVIDER, "GetConditionFor", [PLAYER, 0])
        call(label + " family", CLAW, "GetMorphFamily", [PLAYER])

    def cast(label):
        steps.extend(dict(row, name=label + " " + row["name"]) for row in transform)
        call(label + " link", CLAW, "GetStatus", [PLAYER], 2, poll=True)
        call(label + " race", "Actor", "GetRace", subject=PLAYER["form"])
        call(label + " family", CLAW, "GetMorphFamily", [PLAYER])
        call(label + " muscle", "NiOverride", "GetBodyMorph", [PLAYER, "MuscleArms", SOURCE])
        for region in GAIN:
            key = "CLAWArm" + region
            call(label + " " + region, CLAW, "GetOwnMorph", [PLAYER, key])
            call(label + " read " + region, "NiOverride", "GetBodyMorph", [PLAYER, key, "CLAW.Distribution"])
        call(label + " end", CLAW, "GetStatus", [PLAYER], 2)

    def checkpoint(load):
        action = "load_game" if load else "save_game"
        req = dict(action=action, scope="owned-disposable-profile", saveTag="claw-activity")
        checks = ({"lifecycle.worldReady": True, "lifecycle.pidChanged": False, "lifecycle.generationChanged": True,
                   "lifecycle.oldReferenceTagsInvalidated": True, "lifecycle.destinationCell.editorId": spec["cell"]}
                  if load else {"save.completed": True, "save.ownedByAttempt": True, "save.cell.editorId": spec["cell"]})
        steps.append({"name": action, "tool": "platform", "timeout": 120,
                      "args": dict(operation="input.perform", request=req),
                      "assert": [dict(path=k, equals=v) for k, v in checks.items()]})

    call("EYS ready", PROVIDER, "IsReady", expect=True)
    call("initial person", CLAW, "GetStatus", [PLAYER], 5, poll=True)
    human("before", {"equals": 0.})
    checkpoint(False)
    # 600 seconds in the first submission would saturate the stock daily cap.
    for i, seconds, limit in [(1, 175., .002), (2, 425., .03)]:
        call(f"swim {i}", PROVIDER, "SubmitActivity", ["swim", seconds], True)
        human(f"trained {i}", {"min": limit})
    cast("active")
    checkpoint(True)
    call("person restored", CLAW, "GetStatus", [PLAYER], 5, poll=True)
    human("rollback", {"equals": 0.})
    cast("neutral")
    return spec


def compare(data):
    def read(label):
        return data[label]["returned"]

    human = ("before", "trained 1", "trained 2", "rollback")
    values = [data[label + " source"]["morph"]["value"] for label in human]
    require(values[0] == values[3] == 0 < values[1] < values[2], "Missing change or reversal")
    require(all(read(k + " secondary") == 0 for k in human), "Another arm input is active")
    family = read("before family")
    require(family in ("CLAW.3BA.2.48.Geometry1", "CLAW.CBBE.2.0.3.Geometry1")
            and all(read(k + " family") == family for k in (*human, "active", "neutral")), "Family drift")
    outcomes = {}
    for label, source in (("active", values[2]), ("neutral", values[3])):
        require(read(label + " race")["formId"] == "0x000CDD84" and
                read(label + " link") == read(label + " end") == 2, "Not an applied wolf")
        for name, gain in GAIN.items():
            own = read(label + " " + name)
            require(math.isclose(own, source * gain, rel_tol=1e-5, abs_tol=1e-7)
                    and own == read(label + " read " + name), "Wrong " + label + " " + name)
        outcomes[label] = [read(label + " " + name) for name in GAIN]
    return dict(family=family, humanArm=values, wolfBicepsTriceps=outcomes)


def analyze(folder, edition):
    spec = scenario(edition)
    require(json.loads((folder / "scenario.json").read_bytes()) == spec, "Scenario changed")
    return compare({step["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
                    for i, step in enumerate(spec["steps"])})
