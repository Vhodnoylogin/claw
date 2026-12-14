"""Prepare the isolated own-chest receiver overlay without changing a game profile."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

from stage_player_contact import pinned, require


ROOT = Path(__file__).resolve().parents[4]
SCENES = ROOT.parent / "claw-vr/src/test/resources/inspection/vr-addon"
MASTER = "skse/plugins/cbpcmasterconfig.txt"
COLLISION = "skse/plugins/cbpcollisionconfig.txt"
PROVIDER = "skse/plugins/cbp.dll"
EVENTS = "skse/plugins/cbpcplayercollisioneventconfig.txt"
MOTION = "skse/plugins/cbpconfig_clawcbpcbench.txt"


def rename_receiver(data, old, new, *, expected):
    old, new = old.encode("ascii"), new.encode("ascii")
    require(data.count(old) == expected and new not in data, "Unexpected isolated CBPC receiver rows")
    return data.replace(old, new)


def stage(config_path, fit_path, skeleton_path, lossless_path, palettes_path, output):
    scene = json.loads((SCENES / "player-chest-receiver-0140.json").read_bytes())
    baseline = json.loads((SCENES / scene["baseScene"]).read_bytes())
    config = json.loads(pinned(config_path, scene["baselineConfigSha256"]))
    fit = json.loads(pinned(fit_path, baseline["morphbench"]["fitReceiptSha256"]))
    skeleton = scene["skeleton"]
    lossless = json.loads(pinned(lossless_path, skeleton["losslessReceiptSha256"]))
    candidate = pinned(skeleton_path, skeleton["candidateSha256"])
    palettes = json.loads(pinned(palettes_path, skeleton["paletteLedgerSha256"]))
    receiver = scene["receiver"]
    require(fit["fitted"] == baseline["receiver"] and fit["sourceSphere"] == baseline["source"]["sphere"]
            and receiver["parent"] == fit["fitted"]["node"] and receiver["localTransform"] == "identity",
            "Capsule must retain the reviewed local placement on an identity child")
    require(lossless["sourceSkeleton"]["sha256"] == skeleton["sourceSha256"]
            and lossless["candidate"]["sha256"] == skeleton["candidateSha256"]
            and lossless["rawComparison"]["bytePreservingAppend"] is True
            and lossless["nativeReopenedLeaf"]["parent"] == receiver["parent"]
            and lossless["nativeReopenedLeaf"]["local"] ==
            [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]],
            "Receiver skeleton is not the reviewed identity append")
    require(set(palettes) == {"world", "firstPersonAlias"} and palettes["world"]["asset"]["sha256"] ==
            baseline["body"]["worldNifSha256"], "Expected both exact inventories for the fitted body")
    for inventory in palettes.values():
        shapes = inventory["palettes"]
        require(len(shapes) == inventory["shapeCount"] and shapes and
                all(receiver["node"] not in shape["boneNames"] for shape in shapes) and
                any(receiver["parent"] in shape["boneNames"] for shape in shapes),
                "Expected an unweighted receiver and independently skinned parent")

    files = {}
    for row in config["staged_plugins"]:
        key = row["destination"].replace("\\", "/").casefold()
        require(key not in files, f"Ambiguous base destination: {key}")
        files[key] = row
    require(skeleton["destination"].casefold() not in files and
            "skse/plugins/hdtsmp64.dll" not in files and
            files[PROVIDER]["sha256"] == scene["provider"]["cbpDllSha256"],
            "Baseline must retain the isolated CBPC route without staged FSMP")
    for inventory in palettes.values():
        for destination in inventory["destinations"]:
            key = destination.replace("\\", "/").casefold()
            require(files[key]["sha256"] == inventory["asset"]["sha256"],
                    f"Base projection changed: {destination}")

    def checked_member(key):
        row = files[key]
        return pinned(Path(row["source"]), row["sha256"])

    for key in (PROVIDER, EVENTS, MOTION):
        checked_member(key)
    for inventory in palettes.values():
        asset = inventory["asset"]["sha256"]
        matches = (row for row in files.values() if row["sha256"] == asset)
        for row in matches:
            pinned(Path(row["source"]), asset)

    members = {skeleton["destination"]: candidate}
    for key, count in ((MASTER, 1), (COLLISION, 2)):
        members[files[key]["destination"]] = rename_receiver(
            checked_member(key), receiver["parent"], receiver["node"], expected=count)

    output = output.resolve()
    require(ROOT != output and ROOT not in output.parents and
            not any(part.casefold().startswith(("mo2 ", "mod organizer")) or
                    part.casefold() in {"data", "mods", "overwrite", "profiles", "steamapps"}
                    for part in output.parts), "Choose a detached build directory")
    receipt = {
        "schema": "claw-vr-player-chest-receiver-stage/1",
        "scene": scene["schema"],
        "baselineConfigSha256": scene["baselineConfigSha256"],
        "replaces": {files[key]["destination"]: files[key]["sha256"] for key in (MASTER, COLLISION)},
        "inherits": {files[key]["destination"]: files[key]["sha256"] for key in (PROVIDER, EVENTS, MOTION)},
        "projectedFiles": {name: sha256(data).hexdigest() for name, data in members.items()},
        "receiver": receiver,
        "capsule": {**fit["fitted"], "node": receiver["node"]},
        "requiredWitness": scene["provider"]["autotestRequirement"],
        "status": "offline-ready-runtime-witness-required",
    }
    output.mkdir(parents=True, exist_ok=False)
    for name, data in members.items():
        path = output / "Data" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (output / "RECEIPT.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("config", "fit", "skeleton", "lossless", "palettes", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        result = stage(args.config, args.fit, args.skeleton, args.lossless, args.palettes, args.out)
    except (ValueError, OSError, KeyError) as error:
        sys.exit(f"Chest receiver stage refused: {error}")
    print(json.dumps(result, indent=2))
