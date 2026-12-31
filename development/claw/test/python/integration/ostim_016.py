"""Check the idle framework across one ordinary transformation in the pinned VR profile."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[3] / "claw vr/test/components/vr-body")]

from compatibility_016 import papyrus
from qualification_016 import require

STAGES = ("human", "beast", "returned")
# Local 0x801 in the first light slot of the recorded profile. Verify before calling.
MANAGER = "0xFE000801"
OSTIM_VERSION = 0x07050021
FNIS_CRC = 3371961850


def scenario(sex):
    from sex_dispatch import scenario as body
    spec = body("ostfx", sex)
    spec["name"] = "CLAW VR and idle OStim Standalone " + sex
    steps = spec["steps"]
    for stage, before in zip(STAGES, ("guard1", "active-vanilla-werewolf-timer", None), strict=True):
        at = len(steps) if before is None else next(i for i, row in enumerate(steps) if row["name"] == before)
        steps[at:at] = [
            papyrus(stage + " framework", "Game", "GetFormFromFile", [0x801, "OStim.esp"],
                    checks={"returned.editorId": "OSexIntegrationMainQuest", "returned.formId": MANAGER,
                            "returned.scriptType": "OSexIntegrationMain"}),
            papyrus(stage + " quest", "Quest", "IsRunning", [], MANAGER),
            papyrus(stage + " DLL", "SKSE", "GetPluginVersion", ["OStim"]),
            papyrus(stage + " API", "OSexIntegrationMain", "GetAPIVersion", [], MANAGER),
            papyrus(stage + " threads", "OThread", "GetThreadCount", []),
            papyrus(stage + " AA count", "FNIS_aa2", "GetAAnumber", [0]),
            papyrus(stage + " AA crc", "FNIS_aa2", "GetAAnumber", [2]),
        ]
    return spec


def validate(values):
    versions = []
    for prefix in STAGES:
        def read(what):
            return values[prefix + " " + what]["returned"]
        version = read("DLL")
        quest = read("framework")
        require(quest["formId"] == MANAGER and quest["editorId"] == "OSexIntegrationMainQuest"
                and quest["scriptType"] == "OSexIntegrationMain"
                and read("quest") is True and read("API") == version == OSTIM_VERSION
                and type(read("threads")) is int and read("threads") == 0, "OStim verification failed at " + prefix)
        require(type(read("AA count")) is int and read("AA count") == 0
                and type(read("AA crc")) is int and read("AA crc") & 0xFFFFFFFF == FNIS_CRC,
                "FNIS AA configuration mismatch at " + prefix)
        versions.append(version)
    require(len(set(versions)) == 1, "OStim version changed")
    return {"quest": MANAGER, "api": f"0x{versions[0]:08X}", "idle": list(STAGES),
            "aaModCount": 0, "aaCrc": FNIS_CRC}


def analyze(folder, sex):
    from sex_dispatch import analyze_scenario
    spec = scenario(sex)
    player = analyze_scenario(folder, spec, sex)
    values = {step["name"]: json.loads((folder / f"step-{i:03}.json").read_bytes())
              for i, step in enumerate(spec["steps"])}
    return dict(validate(values), assignedSex=sex, frames=player["frames"], humanRestored=player["humanRestored"],
                shapes=len(player["shapes"]), beastScale=player["beastScale"])
