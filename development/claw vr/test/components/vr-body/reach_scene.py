"""Compare tracked poses with observed Skyrim nodes. No estimate of ground or fingertip contact."""
import json
from math import isfinite
import sys
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parent))
from player_scene import PLAYER, call, settled, step, tracked

POSES = (("idle",1.7,1.), ("down",1.7,.16), ("crouch",.88,.16), ("rise",1.7,1.))
NODES = ("NPC Head [Head]", "NPC Pelvis [Pelv]", "NPC L Hand [LHnd]", "NPC R Hand [RHnd]",
         "NPC L Hand [RHnd]", "NPC R Hand [LHnd]", "NPC L Foot [Lft ]", "NPC R Foot [Rft ]")
SETTINGS = ("lockHeightToBody","playerHeight","bodySize","headInFrontDistance","headAboveDistance","vrScale")


def pose(label, h, y):
    def matrix(x, y, z):
        return dict(matrix=[1,0,0,x,0,1,0,y,0,0,1,z])
    frame = dict(hmd=matrix(0,h,0))
    for side,x in (("left",-.24),("right",.24)):
        frame[side] = dict(**matrix(x,y,-.26), controller=dict(pressed=0,touched=0,axes=[[0,0]]*5))
    yield dict(name=label+" pose", tool="driver", observe=True,
               args=dict(action="publish", frame=frame, holdSeconds=15))
    yield tracked(label+" begin")
    for i in range(12):
        args = dict(kind="world_observer", refs=[PLAYER["form"]], actorState=True,
                    nodes=[dict(ref=PLAYER["form"],name=node,firstPerson=False) for node in NODES])
        yield step(f"{label} sample {i}", "inspect", args, {"ok":True, "refs.0.loaded3D":True})
    yield tracked(label+" end")


def scenario():
    spec = json.loads(Path(__file__).with_name("reach_scene.json").read_bytes())
    rows = []
    for item in spec["steps"]:
        if isinstance(item, str):
            if item == "returned":
                rows.extend(pose(item, 1.70, 1.))
            elif item in ("human", "wolf"):
                for key,h,y in POSES:
                    rows.extend(pose(item+key, h, y))
            else:
                raise ValueError(item)
        else:
            rows.append(item)
    spec["steps"] = rows
    return spec


def check(test, reason):
    if not test:
        raise ValueError(reason)


def verify_tracking(requested, actual):
    for name,expected in requested.items():
        device = actual[name]
        check(device["valid"] and device["connected"] and all(
            abs(a-b)<.001 for a,b in zip(device["matrix"], expected["matrix"], strict=True)),
            "Tracking mismatch: "+name)


def heights(row, wolf):
    actor, = row["refs"]
    check(actor["identity"]["form"] == PLAYER["form"] and actor["loaded3D"]
          and row["space"] == "world" and row["units"] == "skyrim_engine_units", "Wrong space")
    origin = actor["position"][2]
    rig = row["vrPicking"]
    check(rig["status"] == "available" and rig["space"] == "world", "No tracked nodes")
    result = {key:rig["nodes"][key]["world"]["translation"][2]-origin
              for key in ("uprightHmd","leftWand","rightWand")}
    joints = {"head": 0, "pelvis": 1, "left": 4 if wolf else 2, "right": 3,
              "leftFoot": 6, "rightFoot": 7}
    if wolf:
        joints["leftLHnd"] = 2
    for key, index in joints.items():
        node, = [n for n in row["nodes"] if n["name"] == NODES[index] and not n["firstPerson"]]
        check(node["status"] == "available" and node["identity"] == actor["identity"], "Wrong joint")
        result[key] = node["world"]["translation"][2]-origin
    check(all(map(isfinite,result.values())), "Nonfinite observation")
    return result


def analyze(folder):
    spec = scenario()
    read = lambda name: json.loads((folder/name).read_bytes())
    check(spec == read("scenario.json"), "Different scenario")
    state = read("state.json")
    check(state["result"]=="passed" and state["restored"] and not state["restoreErrors"]
          and state["saveCustody"]["status"]=="unchanged" and state["gameTermination"]["exitCode"]==0
          and state["gameTermination"]["kind"]=="normal_close", "Unqualified run")
    def get(i):
        return read(f"step-{i:03}.json")
    values, settings = {}, {}
    identity, last = None, -1
    for i, item in enumerate(spec["steps"]):
        if item["args"].get("function") == "VrikGetSetting":
            form, key = item["name"].rsplit(" ",1)
            settings.setdefault(form,{})[key] = get(i)["returned"]
        if item["tool"] != "driver":
            continue
        label = item["name"][:-5]
        for offset in (1,14):
            verify_tracking(item["args"]["frame"], get(i+offset)["frame"])
        rows = []
        for j in range(i+2,i+14):
            row = get(j)
            current = (row["sessionId"],row["loadGeneration"],row["refs"][0]["identity"])
            identity = identity or current
            check(identity==current and last<row["producerFrame"], "Discontinuous player")
            last = row["producerFrame"]
            rows.append(heights(row,label.startswith("wolf")))
        tail = rows[-4:]
        values[label] = {k:round(median(r[k] for r in tail),2) for k in tail[0]}
        values[label]["wandZSpan"] = round(max(max(r[k] for r in tail)-min(r[k] for r in tail)
                                                for k in ("leftWand","rightWand")),2)
    check(settings["human initial"]==settings["human return"], "Calibration changed")
    return dict(run=folder.name, settings=settings, relativeToActorZ=values)


if __name__ == "__main__":
    print(json.dumps(scenario() if sys.argv[1]=="--scenario" else analyze(Path(sys.argv[1])),indent=2))
