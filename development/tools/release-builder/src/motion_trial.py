"""Build an internal A/B installer from the released SE archive and a rebuilt reader."""
import argparse
import runpy
import tempfile
from pathlib import Path

pkg = runpy.run_path(str(Path(__file__).with_name("package-core-014.py")))
require, content, seven = (pkg[k] for k in ("require", "content", "seven"))
BASE = "eeafd0fc9f4b24db71db6f1f40b671661f47d4b6590e62bd15c1ba1f89587cb0"


def tune(xml):
    before = b'<linearDamping x="0.65" y="0.65" z="0.8"'
    after = b'<linearDamping x="0.75" y="0.75" z="0.8"'
    require(xml.count(before) == xml.count(b"<generic-constraint ") > 0, "Unexpected joint settings")
    return xml.replace(before, after)


def build(base, reader, out, tool):
    require(content(base)["sha256"] == BASE, "Expected released 0.15.0 SE")
    require(not out.exists() and out.suffix == ".7z", "Use a fresh .7z")
    dll = reader / "Release" / Path(pkg["READER"]).name
    require(content(dll)["sha256"] == pkg["read"](reader / "BUILD.json")["sha256"], "Reader mismatch")
    pins = {row["dampedXml"]: row["settlingXml"] for row in
            pkg["read"](pkg["STOCK"] / "ROUTE-PINS.json") if "settlingXml" in row}
    require(len(pins) == 4, "Expected four routes")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "stage"
        seven(tool, "x", base.resolve(), "-o" + str(stage))
        pkg["check_rc_binaries"](stage / pkg["NATIVE"], dll, damped=True)
        for path in (stage / "40 Motion").rglob("*.xml"):
            expected = pins.pop(content(path)["sha256"])
            path.write_bytes(tune(path.read_bytes()))
            require(content(path)["sha256"] == expected and expected.encode() in dll.read_bytes(),
                    "Reader does not admit this XML")
        require(not pins, "Missing motion profile")
        (stage / pkg["READER"]).write_bytes(dll.read_bytes())
        for name in ("fomod/info.xml", "fomod/ModuleConfig.xml", "README.md"):
            p = stage / name
            p.write_bytes(p.read_bytes().replace(b"0.15.0", b"0.16.0-dev.1", 1))
        archive = Path(tmp) / "trial.7z"
        seven(tool, "a", archive, ".", cwd=stage)
        copy = Path(tmp) / "verify"
        seven(tool, "x", archive, "-o" + str(copy))
        members = pkg["tree"](stage)[0]
        require(pkg["tree"](copy)[0] == members, "Re-extraction mismatch")
        archive.rename(out)
        pkg["write"](out.with_suffix(".json"), dict(base=BASE, members=members, **content(out)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("base", "reader", "out"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--tool", default="7z")
    build(**vars(parser.parse_args()))
