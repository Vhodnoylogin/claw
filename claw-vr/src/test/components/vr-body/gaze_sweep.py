"""Recheck a directional TEST VR scene from its original owned eye files.

The test concerns poses and evidence integrity. Review the pixels separately.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

from visibility_intervention import check_mask

DIRECTIONS = (("neutral", 0, 0), ("up", -35, 0), ("left", 0, 55),
              ("right", 0, -55), ("downward", 25, 0), ("deep", 60, 0), ("center", 0, 0))
# Preserve the actual capture labels used by the first pitch-only control.
PITCH_SWEEP = (("neutral", 0, 0), ("downward", 25, 0), ("left", 40, 0),
               ("right", 50, 0), ("deep", 60, 0), ("up", 75, 0), ("center", 0, 0))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pose(frame, expected, position):
    matrix = frame["hmdTrackingMatrix"]
    require(len(matrix) == 3 and all(len(row) == 4 for row in matrix)
            and all(type(v) in (int, float) and math.isfinite(v) for row in matrix for v in row),
            "Invalid tracking matrix")
    actual = tuple(row[3] for row in matrix)
    require(math.dist(actual, position) <= .02, "Unexpected translation")
    a, b = map(math.radians, expected)
    ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
    goal = ((cb, -sb * sa, sb * ca), (0, ca, sa), (-sb, -cb * sa, cb * ca))
    require(max(abs(matrix[i][j]-goal[i][j]) for i in range(3) for j in range(3)) < .02,
            "Pose does not match the requested direction")


def verify(directory, hidden=(), directions=DIRECTIONS):
    def load(name):
        return json.loads((directory / name).read_bytes())
    record = load("CLAW-0140-LIFECYCLE.json")
    observed = record["measurements"]
    game = record["game"]
    pid = game["pid"]
    state = load("state.json")
    result = load("result.json")
    require(state["id"] == result["id"] == directory.name and state["game"] == game and
            result["result"] == "passed" and result["restored"] is True and state["done"] is True
            and state["restored"] is True and state["gameTermination"]["exitCode"] == 0, "Incomplete cycle")
    require(all(observed["assessment"][key] is True for key in (
        "wolfCoefficientsPassed", "humanCleanupPassed", "naturalReturnObserved",
        "worldSplitObserved", "retiredWolfTopologyObserved")), "Incomplete reversion")
    identity = None
    prev = None
    rigs = []
    for side in ("before", "mid", "after"):
        raw = observed["sweep-" + side + "-topology-raw"]
        visible = check_mask(raw, hidden, pid)
        actor = raw["sample"]
        stamp = raw["epoch"], actor["runtimeHandle"]
        require((not prev or stamp == identity and raw["nonce"] == prev[0]+1 and actor["qpcBegin"] > prev[1])
                and actor["qpcEnd"] > actor["qpcBegin"], "Changed actor or observation order")
        identity = stamp
        prev = raw["nonce"], actor["qpcEnd"]
        roots = {r["id"]: r for r in actor["distinctRoots"]}
        rigs.append(dict(firstCulled=roots[actor["roots"]["firstPerson"]]["appCull"]["root"],
                         leftHand=roots[actor["vrRoots"]["leftHand"]]["objects"],
                         leftClavicle=roots[actor["vrRoots"]["leftClavicle"]]["objects"]))
    position = observed["sweep-neutral"]["pose"]["translationMetres"]
    previous = None
    samples = []
    for label, pitch, yaw in directions:
        require(observed["sweep-"+label]["target"] == [pitch, yaw], "Wrong angle")
        for i in (1, 2):
            tag = f"{label}-held-{i}"
            pair = observed[tag+"-mirror-transport"]["eyes"]
            manifest = pair["manifest"]
            require(manifest["gameBirth100ns"] == str(game["birth"]), "Different process")
            for item in ("before", "leftBefore", "rightBefore", "after"):
                frame = manifest[item]
                require(frame["scenePid"] == pid == frame["rendererPid"] and
                        frame["hmdPoseValid"] is True and frame["hmdDeviceConnected"] is True, "Foreign image")
                pose(frame, (pitch, yaw), position)
                if previous is not None:
                    index, instant = previous
                    require(0 < ((frame["frameIndex"]-index) & 0xffffffff) < 2**31
                            and frame["timeSeconds"] > instant, "Stale observation")
                    previous = None
            previous = frame["frameIndex"], frame["timeSeconds"]
            data = {}
            for eye in ("left", "right"):
                png = (directory/"claw-camera-eyes"/tag/(eye+".png")).read_bytes()
                digest = hashlib.sha256(png).hexdigest()
                require(len(png) == pair["eyes"][eye]["bytes"] and digest == pair["eyes"][eye]["sha256"]
                        and png.startswith(b"\x89PNG\r\n\x1a\n"), "Modified eye file")
                data[eye] = digest
            require(data["left"] != data["right"], "Identical left and right image")
            samples.append(dict(label=tag, pitch=pitch, yaw=yaw, images=data))
    return dict(run=directory.name, rigs=rigs, visible=visible, samples=samples,
                scope="Owned OpenVR mirror and held HMD observations. No same-frame or hardware guarantee.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--hide", nargs="+", default=[])
    parser.add_argument("--pitch-sweep", action="store_true")
    args = parser.parse_args()
    print(json.dumps(verify(args.directory, args.hide, PITCH_SWEEP if args.pitch_sweep else DIRECTIONS), indent=2))
