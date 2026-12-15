"""Pack the fixed-profile VR candidate from the reviewed split body and ARMA."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import vr_dispatch as vr
from core_archive import open_tools

pack = open_tools(vr.ROOT / "src/main/python/build-tools/package-core-014.py")
require = pack.require
CONFIG, INFO = "fomod/ModuleConfig.xml", "fomod/info.xml"

# Fixed identity of the body the runtime recognizes. Both weight endpoints
# and the selected legacy mesh come from the same per-sex high endpoint.
PINS = {
    vr.ADDON: "d59b68a4f6b2217e2d22ca9d7cb4fb6a00bbf7aa49fed6399ba2f6c4ddb1c952",
    vr.resource_paths("female", 1): "00f7757f434e9bd5314f3cd39b1435bdb02868caab1bf9031d6fd4f05b452693",
    vr.resource_paths("male", 1): "34c280773d04449eb62b92e64e4f87fa4fac11e0115e895e8ff43050aca849d0",
    vr.resource_paths("female"): "b7a700cddc5cabc31068675f020e1d4bba4c9cdda2847dfc6d9fbb692c8fe845",
    vr.resource_paths("male"): "71dec56941e491d49f05e81010c04cf41fb86a75bca28a6ce5984f75df062849",
}


def project(config, info, members):
    """Read the serialized installer, including both choices and duplicate-source copies."""
    require(config.findtext("moduleName") == info.findtext("Name") == vr.VR_NAME
            and info.findtext("Version") == vr.VR_VERSION
            and vr.CORE_VERSION in info.findtext("Description", ""), "Wrong VR or core version")
    required = ["CLAW.esp", "vrik.esp", "RaceMenu.esp"]
    dependencies, = config.findall("moduleDependencies")
    require(dependencies.get("operator") == "And" and all(d.tag == "fileDependency" for d in dependencies)
            and [d.attrib for d in dependencies] == [dict(file=name, state="Active") for name in required],
            "Active plugin requirements differ")
    require(config.find("conditionalFileInstalls") is None and not config.findall(".//folder"),
            "Unexpected conditional or directory install")
    group, = config.findall("installSteps/installStep/optionalFileGroups/group")
    require(group.get("type") == "SelectExactlyOne", "Require one player choice")
    shared = {name: f"shared/{name}" for name in (*PINS, vr.NOTICE)}
    require(set(members) == {*shared.values(), CONFIG, INFO}, "Unexpected members")
    require(all(members[shared[n]]["sha256"] == digest for n, digest in PINS.items()),
            "VR player resource does not match the reviewed body")
    for sex in vr.SEXES:
        shared[vr.resource_paths(sex, 0)] = shared[vr.resource_paths(sex, 1)]
    common = config.findall("requiredInstallFiles/file")
    require(len(common) == len(shared) and len(config.findall(".//file")) == len(shared) + 2,
            "Wrong number of install entries")
    profiles = {}
    for sex, option in zip(vr.SEXES, group.findall("plugins/plugin"), strict=True):
        alias, = option.findall("files/file")
        require(option.get("name") == f"{sex.capitalize()} player profile"
                and alias.get("destination") == vr.LEGACY_ALIAS, "Incorrect player choice")
        projected = {f.get("destination"): f.get("source") for f in [*common, alias]}
        require(projected == {**shared, vr.LEGACY_ALIAS: shared[vr.resource_paths(sex, 1)]},
                "Missing, duplicate or misrouted VR file")
        profiles[sex] = {path: members[src]["sha256"] for path, src in projected.items()}
    return profiles


def build(esp, resources, tool, output):
    output = output.resolve()
    require(output.suffix.lower() == ".7z" and not output.exists(), "Choose a new .7z output")
    require(esp.name == vr.ADDON and pack.content(esp)["sha256"] == PINS[vr.ADDON],
            "Expected the reviewed VR armor override")
    tool = tool.resolve(strict=True)
    with TemporaryDirectory(dir=output.parent) as td:
        stage, checked, source, archive = (Path(td) / name for name in ("stage", "readback", "vr.zip", "vr.7z"))
        receipt = vr.assemble(esp, resources, source, fixed_profile_fomod=True, release_candidate=True)
        with ZipFile(source) as contents:
            contents.extractall(stage)
        members, names = pack.tree(stage)
        require(receipt["payloadSha256"] == {n: row["sha256"] for n, row in members.items()},
                "Generated ZIP readback mismatch")
        pack.seven(tool, "a", "-t7z", "-mx=9", "-ms=on", "-mmt=1", "-mtm=off", "-mta=off",
                   "-mtc=off", "-bd", archive, ".", cwd=stage)
        pack.seven(tool, "t", "-bd", archive)
        require(pack.archive_inventory(tool, archive) == names, "Unexpected 7z member names")
        pack.seven(tool, "x", "-bd", f"-o{checked}", archive)
        require(pack.tree(checked) == (members, names), "VR archive readback mismatch")
        profiles = project(ET.parse(checked / CONFIG), ET.parse(checked / INFO), members)
        record = vr.verify_record(checked / "shared" / vr.ADDON, frozenset(vr.SEXES))
        zip_bytes = source.stat().st_size
        archive.rename(output)
    return {"archive": str(output), **pack.content(output), "version": vr.VR_VERSION,
            "coreVersion": vr.CORE_VERSION, "sevenZip": pack.content(tool), "zipBytes": zip_bytes,
            "resourceManifestSha256": receipt["resourceManifestSha256"], "members": members,
            "installedSha256": profiles, "record": record, "playerFSMP": False,
            "includesCBPCProfile": False, "gameQualified": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("esp", "resources", "seven-zip", "out"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    path = args.out.with_suffix(".json")
    require(not path.exists(), "Choose a new receipt path")
    result = build(args.esp, args.resources, args.seven_zip, args.out)
    pack.write(path, result)
    print(json.dumps({key: result[key] for key in ("archive", "sha256", "bytes", "zipBytes")}))
