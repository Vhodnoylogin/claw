"""Offline acceptance using the owner's stock mesh, inventory and MorphBench Nifly."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "tools"))
from stock_coat import COATS, variant


def run(stock, inventory, library, work):
    sys.path.insert(0, str(library))
    from pyn.pynifly import NifFile
    NifFile.Load(str(library / "NiflyDLL.dll"))
    paths = inventory.read_text(encoding="utf8").splitlines()
    raw = stock.read_bytes()
    original = NifFile(str(stock))
    with TemporaryDirectory(dir=work) as tmp:
        for coat in COATS:
            data = variant(raw, coat, paths)
            assert data != raw, coat
            path = Path(tmp) / (coat + ".nif")
            path.write_bytes(data)
            model = NifFile(str(path))
            changed = set()
            for a, b in zip(original.shapes, model.shapes, strict=True):
                assert a.name == b.name
                for field in ("verts", "tris", "normals", "uvs", "bone_weights"):
                    assert getattr(a, field) == getattr(b, field), field
                for key, value in a.textures.items():
                    if b.textures[key] != value:
                        assert key in ("Diffuse", "Normal")
                        assert a.name in ("WereWolfLow01:0", "WereWolfLow01:1", "WereWolfLowHead01")
                        changed.add(b.textures[key].lower().replace(chr(92), "/"))
            assert len(changed) == (4 if coat.startswith("dwc-") else 2)
            for missing in changed:
                remaining = [p for p in paths if p.lower().replace(chr(92), "/") != missing]
                assert variant(raw, coat, remaining) == raw
            print(coat, "passed", len(changed), "missing-map controls")
    try:
        variant(raw[:-1], "dwc-p001", paths)
    except ValueError:
        return
    raise AssertionError("accepted foreign geometry")


if __name__ == "__main__":
    run(*(Path(value).resolve() for value in sys.argv[1:]))
