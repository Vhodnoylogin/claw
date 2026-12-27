"""Pack the fixed-profile VR candidate from the reviewed split body and ARMA."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "claw vr/src/components/vr-body"))
import vr_dispatch as vr
from core_archive import open_tools

pack = open_tools(Path(__file__).with_name("package-core-014.py"))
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


def project(config, info, members, *, runtime_sha=None):
    """Read the serialized installer, including both choices and duplicate-source copies."""
    preview = runtime_sha is not None
    version, core = (vr.PREVIEW_VERSION, vr.STATIC_CORE) if preview else (vr.VR_VERSION, vr.CORE_VERSION)
    require(config.findtext("moduleName") == info.findtext("Name") == vr.VR_NAME
            and info.findtext("Version") == version
            and f"CLAW {core}." in info.findtext("Description", ""), "Wrong VR or core version")
    required = ["CLAW.esp", "vrik.esp", "RaceMenu.esp"]
    dependencies, = config.findall("moduleDependencies")
    require(dependencies.get("operator") == "And" and all(d.tag == "fileDependency" for d in dependencies)
            and [d.attrib for d in dependencies] == [dict(file=name, state="Active") for name in required],
            "Active plugin requirements differ")
    require(config.find("conditionalFileInstalls") is None and not config.findall(".//folder"),
            "Unexpected conditional or directory install")
    group, = config.findall("installSteps/installStep/optionalFileGroups/group")
    require(group.get("type") == "SelectExactlyOne", "Require one player choice")
    pins = dict(PINS)
    if preview:
        pins[vr.NATIVE] = runtime_sha
    shared = {name: f"shared/{name}" for name in (*pins, vr.NOTICE)}
    require(set(members) == {*shared.values(), CONFIG, INFO}, "Unexpected members")
    require(all(members[shared[n]]["sha256"] == digest for n, digest in pins.items()),
            "VR player resource does not match the reviewed body or runtime")
    for sex in vr.SEXES:
        shared[vr.resource_paths(sex, 0)] = shared[vr.resource_paths(sex, 1)]
    common = config.findall("requiredInstallFiles/file")
    require(len(common) == len(shared) and len(config.findall(".//file")) == len(shared) + 2,
            "Wrong number of install entries")
    profiles = {}
    for sex, option in zip(vr.SEXES, group.findall("plugins/plugin"), strict=True):
        alias, = option.findall("files/file")
        require(option.get("name") == f"{sex.capitalize()} player profile"
                and option.find("typeDescriptor/type").get("name") == "Optional"
                and alias.get("destination") == vr.LEGACY_ALIAS, "Incorrect player choice")
        projected = {f.get("destination"): f.get("source") for f in [*common, alias]}
        require(projected == {**shared, vr.LEGACY_ALIAS: shared[vr.resource_paths(sex, 1)]},
                "Missing, duplicate or misrouted VR file")
        profiles[sex] = {path: members[src]["sha256"] for path, src in projected.items()}
    return profiles


def runtime_metadata(path):
    """Check the physical DLL and SKSE exports without loading the plugin."""
    pack.x64_dll(path)
    metadata = open_tools(Path(__file__).with_name("package-distribution.py")).pe_metadata(path)
    require(metadata == dict(dataVersion=1, pluginName="CLAWDistribution", pluginVersionPacked=15 << 16,
                             versionIndependenceEx=3, versionIndependence=0,
                             compatibleVersionsPacked=[0x010400F0] + [0] * 15, minimumSKSEVersionPacked=0),
            "Expected only the 0.15.0 Skyrim VR 1.4.15 runtime")
    return metadata


def static_core(archive, tool, folder):
    """Read the checked 0.14 archive. Only its static selection can supply the VR base."""
    receipt = pack.read(archive.with_suffix(".json"))
    digest = pack.content(archive)["sha256"]
    require(receipt["version"] == vr.STATIC_CORE and receipt["edition"] == "se"
            and receipt["sha256"] == digest, "Wrong static core archive or receipt")
    names = pack.archive_inventory(tool, archive)
    pack.seven(tool, "x", "-y", "-bd", f"-o{folder}", archive)
    members, actual = pack.tree(folder)
    require(actual == names and members == receipt["members"], "Core archive member mismatch")
    pack.check_installer(folder, members, receipt["changedMembers"])
    files = pack.install_selection(ET.parse(folder / CONFIG), members, ("off", "off"))
    require(files.get(vr.NATIVE) == pack.NATIVE and "CLAW.esp" in files and "Scripts/CLAWDistributionNative.pex" in files
            and not any(src.startswith("40 Motion/") for src in files.values()), "Expected static base resources")
    profile = pack.read(vr.ROOT.parent / "claw vr/resources/current-014-chest.json")
    for name, expected in profile["inputSha256"].items():
        require(members[files[f"{pack.MESH}/{name}"]]["sha256"] == expected, "VR world body or TRI mismatch")
    return {"sha256": digest, "replacedRuntime": members[pack.NATIVE]["sha256"], "motion": "off/off"}


def build(esp, resources, tool, output, *, runtime=None, core=None):
    output = output.resolve()
    require((runtime is None) == (core is None), "Supply both the static core archive and VR runtime")
    require(output.suffix.lower() == ".7z" and not output.exists(), "Choose a new .7z output")
    require(esp.name == vr.ADDON and pack.content(esp)["sha256"] == PINS[vr.ADDON],
            "Expected the reviewed VR armor override")
    tool = tool.resolve(strict=True)
    preview = {}
    version, core_version = vr.VR_VERSION, vr.CORE_VERSION
    runtime_sha = None
    with TemporaryDirectory(dir=output.parent) as td:
        stage, checked, source, archive = (Path(td) / name for name in ("stage", "readback", "vr.zip", "vr.7z"))
        if runtime is not None:
            version, core_version = vr.PREVIEW_VERSION, vr.STATIC_CORE
            runtime_sha = pack.content(runtime)["sha256"]
            preview["skseMetadata"] = runtime_metadata(runtime)
            preview["staticCore"] = static_core(core, tool, Path(td) / "core")
        receipt = vr.assemble(esp, resources, source, fixed_profile_fomod=True, release_candidate=True, runtime=runtime)
        with ZipFile(source) as contents:
            contents.extractall(stage)
        members, names = pack.tree(stage)
        require(receipt["payloadSha256"] == {n: row["sha256"] for n, row in members.items()},
                "Generated ZIP readback mismatch")
        pack.verify_archive(tool, stage, archive, checked, members, names)
        profiles = project(ET.parse(checked / CONFIG), ET.parse(checked / INFO), members, runtime_sha=runtime_sha)
        if runtime is not None:
            require(runtime_metadata(checked / "shared" / vr.NATIVE) == preview["skseMetadata"], "VR DLL changed")
        record = vr.verify_record(checked / "shared" / vr.ADDON, frozenset(vr.SEXES))
        zip_bytes = source.stat().st_size
        archive.rename(output)
    return {"archive": str(output), **pack.content(output), "version": version, **preview,
            "coreVersion": core_version, "sevenZip": pack.content(tool), "zipBytes": zip_bytes,
            "resourceManifestSha256": receipt["resourceManifestSha256"], "members": members,
            "installedSha256": profiles, "record": record, "playerFSMP": False,
            "includesCBPCProfile": False, "gameQualified": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("esp", "resources", "seven-zip", "out"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--runtime", type=Path, help="0.15 development build of CLAWDistribution.dll for VR only")
    parser.add_argument("--core", type=Path, help="0.14.0 SE archive with its adjacent JSON build receipt")
    args = parser.parse_args()
    path = args.out.with_suffix(".json")
    require(not path.exists(), "Choose a new receipt path")
    result = build(args.esp, args.resources, args.seven_zip, args.out, runtime=args.runtime, core=args.core)
    pack.write(path, result)
    print(json.dumps({key: result[key] for key in ("archive", "sha256", "bytes", "zipBytes")}))
