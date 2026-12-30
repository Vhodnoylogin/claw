"""Create a private Standard-only change for comparing tracked height against 0.15.0."""
import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from package_vr_fomod import CONFIG, INFO, VERSION, pack, project, require, runtime_metadata, unpack, vr

BASE = "ce341244148cd8efefb5f359918c895c6d0c2c91b1c01d11f514e0a3a7139432"


def build(base, dll, tool, output):
    receipt = output.with_suffix(".json")
    require(output.suffix == ".7z" and not output.exists() and not receipt.exists(), "Fresh output required")
    require(pack.content(base)["sha256"] == BASE, "Use the final VR Body 0.15.0 installer")
    with TemporaryDirectory(dir=output.parent) as temp:
        tmp = Path(temp)
        stage = unpack(tool, base, tmp / "stage")
        profiles = project(ET.parse(stage / CONFIG).getroot(), pack.tree(stage)[0])
        runtime = stage / "standard" / vr.NATIVE
        runtime.write_bytes(dll.read_bytes())
        digest = pack.content(runtime)["sha256"]
        for sex in ("male", "female"):
            plain = profiles[sex + "-standard"]
            require(plain[vr.NATIVE] != digest, "Identical to control")
            plain[vr.NATIVE] = digest
        info = ET.parse(stage / INFO)
        info.find("Version").text = "0.16.0-dev.1"
        info.find("Description").text = "Private height trial. Choose Standard. CBPC remains at 0.15.0."
        info.write(stage / INFO, encoding="utf-8", xml_declaration=True)
        members, names = pack.tree(stage)
        archive, checked = tmp / "trial.7z", tmp / "checked"
        pack.verify_archive(tool, stage, archive, checked, members, names)
        runtime_metadata(checked / "standard" / vr.NATIVE, VERSION)
        report = dict(base=BASE, gameQualified=False, installedSha256=profiles, members=members,
                      **pack.content(archive))
        archive.rename(output)
        pack.write(receipt, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("base", "dll", "tool", "out"):
        parser.add_argument(flag, type=Path)
    args = parser.parse_args()
    build(*(p.resolve() for p in (args.base, args.dll, args.tool, args.out)))
