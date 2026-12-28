"""Reproduce the 0.15 SE player scenario from a checked MorphBench reference. Never launches Skyrim."""
import argparse
import json
from pathlib import Path

from autotest_geometry import read, require
from gravity_reference import BELLY, BREAST, MORPHS, gravity_options
from gravity_scene import observation_steps, trait_steps

PLAYER, BASE = "0x00000014", "0x00000007"
NORD, WOLF = "0x00013746", "0x000CDD84"
CLAW, SOURCE, OWNER = "CLAWDistributionNative", "CLAW.AdapterTest", "CLAW.Distribution"
FIXTURE = dict(saveStem="Autotest_20261028_175824_9c9a70_baseline_save",
               essSha256="0eab8c2f87be9ba00753606e2c45ea21b5973d459b09652b46040fed3c4d0171",
               skseSha256="fc15c73318ee5ae0071540831fa648c87938c0e2b6d265e3c6dac48bfbad4be5")
OPTIONS = {"both": (True, True), "abdomen": (True, False), "breast": (False, True),
           "static": (False, False), "offline": (True, True), "baseline": (True, True),
           "zero": (True, True), "abdomenzero": (True, False), "breastzero": (False, True)}
# Also request the neighboring reference bones on static and provider-absent controls.
NEIGHBORS = (*BREAST, "NPC L PreBreast P1", "NPC R PreBreast P1", "NPC Spine [Spn0]", "NPC Jaw [Jaw]",
             "NPC L ForearmTwist2 [LLt2]", "NPC L Finger00 [RF00]", *BELLY)


def checks(fields):
    return [dict(path=k, equals=v) for k, v in fields.items()]


def call(label, script, function, *args, target=None, expected=None, timeout=25, poll=False):
    data = dict(action="call", script=script, function=function, args=list(args), timeoutMs=6000)
    if target:
        data["self"] = {"form": target}
    predicates = checks({"called": True})
    if expected is not None:
        predicates.append(dict(path="returned", equals=expected))
    result = {"name": label, "tool": "papyrus", "args": data, "timeout": timeout, "assert": predicates}
    if timeout == 25:
        result["poll"] = poll
    if poll:
        result["guardWorld"] = True
    return result


def observe(label, female, race, seconds):
    return {"name": label, "tool": "inspect", "timeout": seconds, "guardWorld": True, "poll": True,
            "args": dict(kind="world_observer", refs=[PLAYER], actors=True,
                         nodes=[dict(ref=PLAYER, name="NPC Root [Root]", firstPerson=False)]),
            "assert": checks({"ok": True, "refs.0.identity.form": PLAYER, "refs.0.loaded3D": True,
                              "refs.0.actor.race": race, "refs.0.actor.sex": int(female),
                              "nodes.0.status": "available"})}


def trial(reference, profile):
    female = reference["sex"] == "female"
    family = profile["id"]
    actor = dict(form=PLAYER)
    inputs = (("Breasts", .5), ("BigBelly", .75)) if female else (("BellyPot", .75), ("BellyRounder", .5))

    def race(name):
        row = call(name, "Actor", "GetRace", target=PLAYER)
        row["assert"] += checks({"returned.formId": NORD})
        return row

    def status(name, expected):
        return call(name, CLAW, "GetStatus", actor, expected=expected, poll=True)

    yield {"name": "world", "tool": "inspect", "args": {"kind": "scene"},
           "assert": checks({"playerLoaded": True, "cell.editorId": "QASmoke"})}
    yield race("race")
    for name in ("male", "female"):
        yield call(name + " profiles", CLAW, "GetMorphFamilies", name == "female")
    for name, fn, value in (("stage", "GetCurrentStageID", 1), ("running", "IsRunning", True)):
        yield call("human-fixture-initializer-" + name, "Quest", fn, target="0x0004B2D9", expected=value, timeout=15)
    if female:
        change = dict(action="set-sex", actor=dict(reference=PLAYER, base=BASE), sex="female")
        yield {"name": "choose-disposable-female-3ba", "tool": "platform", "timeout": 20,
               "args": dict(operation="object.perform", request=change),
               "assert": checks({"actor.reference": PLAYER, "actor.race": NORD, "actor.sex": "female"})}
        yield call("female", "ActorBase", "GetSex", target=BASE, expected=1)
    for key, value in inputs:
        yield call("source set " + key, "NiOverride", "SetBodyMorph", actor, key, SOURCE, value)
        yield call("source check " + key, "NiOverride", "GetBodyMorph", actor, key, SOURCE, expected=value)
    yield call("bind", CLAW, "ConfigureMorphFamily", actor, family, expected=True)
    yield status("bound", 5)
    yield call("refresh", CLAW, "Refresh", actor, expected=True)
    yield status("human", 5)
    yield call("family", CLAW, "GetMorphFamily", actor, expected=family)
    yield call("cast-vanilla-beast-form-once", "Spell", "Cast", actor, None, target="0x00092C48", timeout=15)
    yield observe("observe-current-3ba-wolf" if female else "observe-current-himbo-wolf", female, WOLF, 50)
    yield status("body", 2)
    yield call("use-third-person-world-route", "Game", "ForceThirdPerson", timeout=15)
    for name in ("GetLastError", "GetBeastWeight"):
        yield call(name, CLAW, name, actor)
    yield from trait_steps(profile)
    for key in MORPHS:
        yield call("own " + key, CLAW, "GetOwnMorph", actor, key)
        yield call("aggregate " + key, "NiOverride", "GetBodyMorph", actor, key, OWNER)
    for row in observation_steps(reference, solver=bool(reference["enabled"]), names={"body": "BODY"}):
        if not reference["enabled"] and row["name"].startswith("CLAW surface "):
            select = row["args"]["request"]["selection"]
            select["nodes"] = sorted(set(select.get("nodes", ())).union(NEIGHBORS))
        yield row

    # Only the disposable fixture's expiry is advanced. No change to time scale or player race.
    yield call("active-vanilla-werewolf-timer", "Quest", "IsRunning", target="0x0002BA16", expected=True, timeout=20)
    for label, form in (("game-days", "0x00000039"), ("normal-expiry", "0x0002BA19")):
        row = call("observed-positive-" + label, "GlobalVariable", "GetValue", target=form, timeout=20)
        row["assert"].append(dict(path="returned", min=.0001))
        yield row
    yield call("advance-only-disposable-wolf-expiry", "GlobalVariable", "SetValue", .00001,
               target="0x0002BA19", timeout=20)
    yield observe("wait-normal-return-to-original-human", female, NORD, 175)
    yield status("back", 5)
    for key, _ in inputs:
        yield call("clear " + key, "NiOverride", "ClearBodyMorph", actor, key, SOURCE)
    for key in MORPHS:
        yield call("clearance " + key, "NiOverride", "GetBodyMorph", actor, key, OWNER, expected=0.)
    yield race("verified human")
    yield call("restore-ordinary-first-person-before-quit", "Game", "ForceFirstPerson", timeout=15)
    yield call("verify-ordinary-first-person-camera", "Game", "GetCameraState", expected=0, timeout=15)


def scenario(case, reference, catalog):
    sex = reference["sex"]
    require(sex in ("female", "male") and case in OPTIONS, "Unknown gravity scenario")
    installed = gravity_options(sex, *OPTIONS[case])
    require(reference["zero"] == case.endswith("zero") and reference["fallback"] == (case == "offline")
            and tuple(reference["installed"]) == installed
            and tuple(reference["enabled"]) == (() if case == "offline" else installed), "Wrong reference")
    require(not case.endswith("zero") or installed, "No driver to test with zero gravity")
    if installed:
        require(reference["jointDampingZ"] == (.65 if case == "baseline" else .8), "Wrong damping profile")
    family = "CLAW.3BA.2.48.Geometry1" if sex == "female" else "CLAW.HIMBO.5.8.Geometry1"
    profile, = (p for p in catalog["profiles"] if p["id"] == family)
    return dict(schemaVersion=1, cell="QASmoke", requireSaveCustody=True, fixture=dict(FIXTURE),
                steps=list(trial(reference, profile)), name=f"CLAW 015 SE {case} {sex}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=OPTIONS)
    parser.add_argument("reference", type=Path)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = scenario(args.case, read(args.reference), read(args.catalog))
    with args.output.open("x", encoding="utf8") as dest:
        json.dump(result, dest, indent=2)
        dest.write("\n")
