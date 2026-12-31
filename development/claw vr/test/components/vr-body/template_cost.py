"""Measure serialized blocks against two complete game inventories. No GPU estimate."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "src/components/vr-body")]
from sex_dispatch import analyze, check
import player_mesh as mesh


def measure(raw, inventories):
    model = mesh.Nif(raw)
    result = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
    seen = set()
    for sex, prefix in mesh.PREFIX.items():
        shapes = inventories[sex]
        sizes = {}
        for i in mesh.ids(model, "BSTriShape"):
            key = mesh.name(model, i)
            if not key.startswith(prefix):
                continue
            name = key[len(prefix):].lower()
            check(name in shapes and name not in sizes, "Unexpected shape")
            skin = mesh.word(model.blocks[i], 92)
            data, part = struct.unpack_from("<II", model.blocks[skin])
            ids = {i, skin, data, part}
            check(len(ids) == 4 and not (ids & seen), "Duplicate or shared blocks")
            seen.update(ids)
            check(model.kind(data) == "NiSkinData" and model.kind(part) == "NiSkinPartition",
                  "Expected an SSE skin")
            length, stride = struct.unpack_from("<II", model.blocks[part], 4)
            check(stride > 0 and length == stride * shapes[name][0], "Vertex extent mismatch")
            sizes[name] = sum(len(model.blocks[j]) for j in ids)
        check(shapes.keys() == sizes.keys(), "Missing shape")

        def total(names):
            return {"triangles": sum(shapes[k][1] for k in names),
                    "blockBytes": sum(sizes[k] for k in names)}

        result[sex] = {"all": total(shapes), "culled": total([k for k in shapes if shapes[k][2]]),
                       "head": total(["head"]), "tailTip": total(["fur_tailtip"])}
    check(len(seen) == 4 * len(mesh.ids(model, "BSTriShape")), "Unaccounted geometry")
    return result


def compare(template, label, male, female):
    raw = template.read_bytes()
    inventories = {}
    for sex, folder in (("male", male), ("female", female)):
        pins = json.loads((folder / "state.json").read_bytes())["configuration"]["vfs_pins"]
        check([p.get("sha256") for p in pins if p["path"].replace("\\", "/").lower().endswith(
            "/1stperson_werewolf_hands.nif")] == [sha256(raw).hexdigest()], "Template changed")
        inventories[sex] = analyze(folder, label, sex)["shapes"]
    return measure(raw, inventories)


if __name__ == "__main__":
    _, template, label, male, female = sys.argv
    print(json.dumps(compare(Path(template), label, Path(male), Path(female)), indent=2))
