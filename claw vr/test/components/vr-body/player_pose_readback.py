"""Verify the held player hand controls and report stance, without inferring ground contact."""
import argparse
import json
import math
from pathlib import Path

from gaze_sweep import require

SIDES = ("left", "right")


def read_pose(frame):
    """Return actor bone and wand offsets in the horizontal HMD frame, in game units."""
    vr = frame["vrPicking"]["nodes"]
    head = vr["uprightHmd"]["world"]
    rotation = head["rotationRowMajor"]

    def relative(world):
        v = [x - y for x, y in zip(world["translation"], head["translation"], strict=True)]
        require(len(v) == 3 and len(rotation) == 9 and all(math.isfinite(x) for x in v + rotation),
                "Invalid pose")
        return [sum(v[i] * rotation[i * 3 + j] for i in range(3)) for j in range(3)]

    def limb(key):
        node, = (n for n in frame["nodes"] if n["name"] == key and not n.get("firstPerson"))
        require(node["status"] == "available", "Unavailable limb " + key)
        return relative(node["world"])

    result = {}
    for side in SIDES:
        prefix = "NPC " + side[0].upper() + " "
        # These are XP32 skin joints. The symmetric human names include unweighted aliases.
        hand = limb(prefix + "Hand [RHnd]")
        hip = limb(prefix + "Thigh [LThg]")
        knee = limb(prefix + "Calf [LClf]")
        foot = limb(prefix + "Foot [Lft ]")
        result[side] = dict(wrist=hand, wand=relative(vr[side + "Wand"]["world"]),
                            hip=hip, knee=knee, foot=foot,
                            lengths=[math.dist(hip, knee), math.dist(knee, foot)])
    result["footSpan"] = result["right"]["foot"][0] - result["left"]["foot"][0]
    return result


def verify_step(base, raised, side):
    """A 16 cm move at the measured 77 GU/m must not lift the other paw."""
    for arm in SIDES:
        target = (0., 0., 12.32 if side == arm else 0.)
        for channel in ("wand", "wrist"):
            delta = [b - a for a, b in zip(base[arm][channel], raised[arm][channel], strict=True)]
            require(math.dist(delta, target) < .15, "Unexpected " + arm + " " + channel + " delta")



def verify_rig_log(lines):
    """Accept only full player-owned lease cycles, including any move/idle transitions."""
    import re
    lease = spread = restored = False
    cycles = holds = 0
    for line in lines:
        if "CLAW player rig applied" in line:
            require(not lease and "actor=14 aliases=22 marker=true" in line, "Invalid rig attachment")
            lease = True
        elif "CLAW grounded stance applied" in line:
            require(lease and not restored and not spread and "applied 6/6" in line, "Invalid stance")
            holds += 1
            spread = True
        elif "CLAW grounded stance restored" in line:
            require(lease and spread and "restored 6/6" in line, "Incomplete stance restoration")
            spread = False
        elif "CLAW restored child route" in line:
            require(lease and not restored and not spread and
                    re.search(r"route true slot=[0-9]+ original=true\b", line), "Wrong wrist route")
            restored = True
        elif "CLAW player rig released" in line:
            require(lease and restored and not spread and
                    "aliases=22/22 markerDetached=true" in line, "Incomplete rig restoration")
            cycles += 1
            lease = restored = False
    require(not lease and cycles and holds, "Missing or incomplete rig trace")
    return {"leases": cycles, "idleEntries": holds}


def gait(samples):
    """Verify an idle to direct-wand motion to idle transition on the active player."""
    require(samples.get("forward-settings") == [True, False] and not samples.get("gait-source-error"),
            "Direct movement was not established")
    identity = [1, 0, 0, 0, 1, 0, 0, 0, 1]
    actor = None
    previous = -1
    held, travelled = {}, []
    for key in ("before", "moving", "moving2", "after"):
        sample = samples["gait-" + key]
        player, = sample["refs"]
        who = (sample["sessionId"], sample["loadGeneration"], player["identity"], player["cellForm"])
        if actor is None:
            actor, start = who, player["position"]
        require(actor == who and player["identity"]["form"] == "0x00000014" and
                player["baseForm"] == "0x00000007" and player["loaded3D"] is True and
                previous < sample["producerFrame"], "Player, world or frame mismatch")
        previous = sample["producerFrame"]
        pos = player["position"]
        require(len(pos) == 3 and all(math.isfinite(v) for v in pos), "Invalid position")
        travelled.append(math.dist(start[:2], pos[:2]))
        angles = []
        for name in ("CME L Thigh [LThg]", "CME R Thigh [RThg]"):
            joint, = (node for node in sample["nodes"] if node["name"] == name)
            require(joint["identity"] == player["identity"] and joint["status"] == "available"
                    and joint["firstPerson"] is False, "Unowned stance helper")
            rotation = joint["local"]["rotationRowMajor"]
            require(len(rotation) == 9 and all(math.isfinite(v) for v in rotation), "Invalid rotation")
            angles.append(rotation)
        held[key] = angles
    require(travelled[2] > travelled[1] > 0 and travelled[2] >= 10, "No observed forward progress")
    for i in (0, 1):
        require(math.dist(held["before"][i], identity) > .01 and
                math.dist(held["before"][i], held["after"][i]) < 1e-5, "Did not resume the same idle pose")
        require(all(math.dist(held[k][i], identity) < 1e-5 for k in ("moving", "moving2")),
                "An idle rotation remained during movement")
    return {"travelGU": travelled, "lastFrame": previous}


def analyse(m):
    require(m["original-parameters"] == m["restored-parameters"], "Unrestored calibration")
    settings = m["trial-parameters"]
    require((settings["headInFrontDistance"], settings["headAboveDistance"]) == (16, 23),
            "Different test camera")
    ref = m["human-state"]["incarnation"]
    poses = {}
    previous = -1
    for tag, angle in (("neutral", 0), ("deep", 60), ("left", 60), ("right", 60),
                       ("steep", 75), ("floor", 88)):
        label = "trial-" + tag
        sample = m[label + "-limbs"]
        require(all(sample[k] == ref[k] for k in ("sessionId", "loadGeneration"))
                and sample["producerFrame"] > previous, "Stale frame or different world")
        previous = sample["producerFrame"]
        require(m["sweep-" + label]["target"] == [angle, 0], "Unexpected gaze command")
        poses[tag] = read_pose(sample)
    for side in SIDES:
        verify_step(poses["deep"], poses[side], side)
    return poses


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    capture = json.loads(parser.parse_args().capture.read_bytes())
    print(json.dumps(analyse(capture["measurements"]), indent=2))
