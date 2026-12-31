"""Observe both sexes on a single VR installation. No equipment or mesh edits."""
from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reach_scene import scenario as reach, SETTINGS

PLAYER = {"reference": "0x00000014", "base": "0x00000007"}
OBSERVATIONS = (0.352, 0.3535, 0.355, 0.3575, 0.3605)
# Independent totals from the original split bodies, before building the template.
EXPECTED = {"male": (22, 100046, 31224, 1310, 8254, 27293),
            "female": (21, 99191, 26889, 2166, 7429, 28409)}


def scenario(label, sex):
    if sex not in EXPECTED:
        raise ValueError(sex)
    spec = reach()
    steps = spec["steps"]
    out = steps[:12]

    def add(name, tool, args, checks, **options):
        out.append({"name": name, "tool": tool, "args": args, **options,
                    "assert": [{"path": p, "equals": v} for p, v in checks.items()]})

    def identity(name, before=False):
        add(name, "platform", {"operation": "world.read", "request": {
            "quantity": "actor-base-weight", "actor": PLAYER}},
            {"actor.sex": sex, **({"actor.loaded3D": True} if before else {})},
            **({"timeout": 20} if before else {}))

    if sex == "female":
        add("change disposable human", "platform", {"operation": "object.perform", "request": {
            "action": "set-sex", "actor": PLAYER, "sex": sex}}, {"action.completed": True}, timeout=30)
    identity("player sex", True)
    out.extend(steps[72:76])
    for day in OBSERVATIONS:
        stamp = f"wolf {day} "
        gate = deepcopy(steps[77])
        gate["name"] = f"time {day}"
        gate["assert"][-1]["min"] = day
        out.extend((gate, dict(steps[84], name=stamp + "inventory")))
        add(stamp + "status", "papyrus", steps[76]["args"], {"called": True})
        add(stamp + "rig", "papyrus", steps[80]["args"], {"called": True})
        identity(stamp + "identity")
    out.extend(steps[145:156])
    identity("returned sex", True)
    return dict(spec, name=f"CLAW 016 native dispatch {label}-{sex}", steps=out)


def check(value, error):
    if not value:
        raise ValueError(error)


def inventory(rows, sex):
    shapes = {x["name"].lower(): x for x in rows}
    check(len(shapes) == len(rows) and all(x["skinned"] for x in rows), "Extra or duplicate shape")
    check({"head", "body", "body_clawchest", "claws", "fur_back", "fur_tailtip"} <= shapes.keys(),
          "Incomplete player model")
    check(shapes["head"]["appCulled"] and not shapes["body"]["appCulled"] and
          not shapes["body_clawchest"]["appCulled"] and not shapes["claws"]["appCulled"], "Visibility")
    actual = (len(rows), sum(x["vertexCount"] for x in rows),
              sum(x["vertexCount"] for x in rows if x["appCulled"]),
              *(shapes[k]["vertexCount"] for k in ("body_clawchest", "head", "fur_back")))
    check(actual == EXPECTED[sex], ("Unexpected player mesh", sex, actual))
    return {k: (s["vertexCount"], s["triangleCount"], s["appCulled"]) for k, s in shapes.items()}


def analyze(folder, label, sex):
    return analyze_scenario(folder, scenario(label, sex), sex)


def analyze_scenario(folder, spec, sex):
    """Accept an exact expected scenario with additional compatibility probes."""
    def read(name):
        return json.loads((folder / name).read_bytes())

    state = read("state.json")
    check(read("scenario.json") == spec, "Scenario drift")
    check(state["result"] == "passed" and state["restored"] and not state["restoreErrors"] and
          state["saveCustody"]["status"] == "unchanged" and state["gameTermination"]["kind"] == "normal_close"
          and state["gameTermination"]["exitCode"] == 0, "Incomplete session")
    values = {s["name"]: read(f"step-{i:03}.json") for i, s in enumerate(spec["steps"])}
    human = values["player sex"]["actor"]
    check(human == values["returned sex"]["actor"] and human["sex"] == sex and
          human["race"] != "0x000CDD84" and human["loaded3D"], "Human form mismatch")
    settings = {k: values["human initial " + k]["returned"] for k in SETTINGS}
    check(all(values["human return " + k]["returned"] == v for k, v in settings.items()), "Calibration")
    frames, captured, scales = [], None, []
    for day in OBSERVATIONS:
        key = f"wolf {day} "
        actor = values[key + "identity"]["actor"]
        check(actor == dict(human, race="0x000CDD84"), "Beast identity")
        check(values[key + "status"]["returned"] == 2, "CLAW did not apply")
        sample = values[key + "inventory"]["result"]
        geom = sample["geometry"]
        check(sample["actor"]["form"] == 20 and not sample["truncated"] and
              geom["matchCount"] == len(geom["matches"]), "Partial player inventory")
        measured = inventory(geom["matches"], sex)
        check(captured is None or measured == captured, "Inventory changed")
        captured = measured
        frames.append(sample["producerFrame"])
        scales.append(values[key + "rig"]["returned"])
    check(all(x < y for x, y in zip(frames, frames[1:])), "Stale frame")
    check(len(set(scales)) == 1 and scales[0] > settings["bodySize"], "Unexpected VRIK scale")
    return dict(run=folder.name, steps=len(spec["steps"]), sex=sex, frames=frames,
                humanRestored=True, human=settings, beastScale=scales[0], shapes=captured)
