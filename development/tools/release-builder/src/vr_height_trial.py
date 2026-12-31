"""Create a private Standard or paired package for comparing tracked height against 0.15.0."""
import argparse
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from package_vr_fomod import CONFIG, INFO, RECIPE, VERSION, pack, project, require, runtime_metadata, unpack, vr

BASE = "ce341244148cd8efefb5f359918c895c6d0c2c91b1c01d11f514e0a3a7139432"


def build(base, dll, tool, output, contacts=None):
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
        if contacts:
            target = stage / "contacts" / vr.NATIVE
            target.write_bytes(contacts.read_bytes())
            cbpc = pack.content(target)["sha256"]
            require(cbpc not in (digest, profiles["male-cbpc"][vr.NATIVE]), "Invalid CBPC trial")
            for sex in ("male", "female"):
                profiles[sex + "-cbpc"][vr.NATIVE] = cbpc
        info = ET.parse(stage / INFO)
        info.find("Version").text = "0.16.0-dev.2" if contacts else "0.16.0-dev.1"
        info.find("Description").text = "Private Standard and CBPC trial." if contacts else "Private height trial. Choose Standard. CBPC remains at 0.15.0."
        info.write(stage / INFO, encoding="utf-8", xml_declaration=True)
        members, names = pack.tree(stage)
        archive, checked = tmp / "trial.7z", tmp / "checked"
        pack.verify_archive(tool, stage, archive, checked, members, names)
        runtime_metadata(checked / "standard" / vr.NATIVE, VERSION)
        if contacts:
            runtime_metadata(checked / 'contacts' / vr.NATIVE, VERSION, contact_layout=RECIPE['layout'])
        report = dict(base=BASE, gameQualified=False, installedSha256=profiles, members=members,
                      **pack.content(archive))
        archive.rename(output)
        pack.write(receipt, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("base", "dll", "tool", "out"):
        parser.add_argument(flag, type=Path)
    parser.add_argument("--contacts", type=Path)
    args = parser.parse_args()
    build(args.base.resolve(), args.dll.resolve(), args.tool.resolve(), args.out.resolve(), args.contacts)
