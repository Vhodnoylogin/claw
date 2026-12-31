"""Separate HIGGS / PLANCK and player CBPC trials under Skyrim Autotest."""
import copy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reach_scene import scenario as reach


def scenario(mode, observer_version="1.1.2"):
    if mode == "reactivate":
        from view_cycles import scenario as cycles
        spec = cycles("repeat")
        holds = scenario("cbpc", observer_version)["steps"][29:-16]
        assert holds[0]["name"] == "arm" and holds[-1]["name"] == "hold 4"
        out = []

        def checkpoint(name):
            out.append(dict(copy.deepcopy(holds[0]), name="checkpoint " + name))

        for step in spec["steps"]:
            if step["name"].endswith("active-vanilla-werewolf-timer"):
                index = step["name"][0]
                for row in holds:
                    if row["name"] == "arm" and index == "1":
                        continue
                    out.append(dict(copy.deepcopy(row), name=index + " " + row["name"]))
                    # On slow frames a full pose can exceed the 128-event
                    # ring. Keep the final nine pose samples for settling.
                    if row["name"].endswith((" 6", " 12")):
                        checkpoint(index + " pose " + row["name"])
            if step["name"] == "1 wolf settled":
                # During the long second cast keep consecutive ring buffers
                # overlapping. Never score transition callbacks as a hold.
                for tick in range(360, 372):
                    gate = copy.deepcopy(step)
                    gate["name"] = f"second cast time {tick}"
                    gate["assert"][-1]["min"] = tick / 1000
                    out.append(gate)
                    checkpoint(str(tick))
                step["assert"][-1]["min"] = .372
            out.append(step)
            if step["name"] in ("0 advance-only-disposable-wolf-expiry", "0 human return",
                                "0 returned end", "0 timer ended", "1 wolf", "1 wolf settled",
                                "1 inventory", "1 wolfidle sample 4", "1 human return", "1 returned end"):
                checkpoint(step["name"])
        return dict(spec, name="CBPC reactivation", steps=out)
    if mode not in ("npc", "cbpc"):
        raise ValueError(mode)
    s = reach()
    a = s["steps"]
    npc = mode == "npc"
    steps = a[:16] + a[72:85]
    assert a[85]["tool"] == "driver" and a[87]["args"]["kind"] == "world_observer"

    def add(name, tool, args, checks):
        steps.append({"name": name, "tool": tool, "args": args,
                      "assert": [dict(path=k, equals=v) for k, v in checks.items()]})

    def listen(label):
        args = dict(extension="autotest.cbpc", version=observer_version, operation="sample", request=dict(targetFormId=20))
        add(label, "test-extension", args, {"result.actor.form": 20, "result.cbpc.sinkReady": True,
                                           "result.cbpc.moduleLoaded": True})

    def pose(label, xyz, grip=False):
        move = copy.deepcopy(a[85])
        move["name"] = label + " move"
        frame = move["args"]["frame"]
        for key, pos in [("left", [-.57, 1.38, .20]), ("right", xyz), ("hmd", [0, 1.65, 0])]:
            frame[key]["matrix"][3::4] = pos
        if grip:
            frame["right"]["controller"].update(pressed=4, touched=4)
        steps.append(move)
        for i in range(10 if npc else 22):
            steps.append(dict(copy.deepcopy(a[87]), name=f"{label} {i}"))

    if npc:
        def pap(label, script, func, args):
            call = dict(action="call", script=script, function=func, args=args, timeoutMs=6000)
            add(label, "papyrus", call, {"called": True})

        pap("place", "CLAWReachFixture", "Place", [])
        for i, z in enumerate([-.30, -.62, -.85, -.95, -1.05, -1.10, -.91, -.60, -.32]):
            pose(str(i), [.06, 1.41, z], grip=i in (4, 5, 6))
            pap(f"npc {i}", "CLAWReachFixture", "Read", [])
            pap(f"held {i}", "HiggsVR", "GetGrabbedObject", [False])
            pap(f"node {i}", "HiggsVR", "GetGrabbedNodeName", [False])
    else:
        listen("arm")
        # Previous male chest probe, slot 13. Events identify a node, not a slot.
        far = [.55, 1.37, -.25]
        near = [.19095, 1.31748, .07818]
        for i, pos in enumerate([far, near, far, near, far]):
            pose(str(i), pos)
            steps.append(dict(copy.deepcopy(a[86]), name=f"tracked {i}"))
            listen(f"hold {i}")
    return dict(s, name="CLAW " + mode, steps=steps + a[145:161])


if __name__ == "__main__":
    print(json.dumps(scenario(sys.argv[1]), indent=2))
