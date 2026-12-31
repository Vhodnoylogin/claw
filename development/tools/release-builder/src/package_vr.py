"""Pack the fixed-profile VR candidate from the reviewed split body and ARMA."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from shutil import copyfile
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
# The 30 static destinations retained after replacing the SE DLL. Includes scripts, ESP and matrices.
STATIC_SELECTION = "1ddada3f0ce1435339716a1b522671052904aeb96012f9c84d7b123f9d08106e"
# Same 30 files with the local PEX source path, user and machine removed.
PUBLIC_SELECTION = "e1fbf52e2e1e187b1f42462027d54221fb2ba1096a64b65ac1680642e9683ad8"

# Fixed identity of the body the runtime recognizes. Both weight endpoints
# and the selected legacy mesh come from the same per-sex high endpoint.
PINS = {
    vr.ADDON: "d59b68a4f6b2217e2d22ca9d7cb4fb6a00bbf7aa49fed6399ba2f6c4ddb1c952",
    vr.resource_paths("female", 1): "00f7757f434e9bd5314f3cd39b1435bdb02868caab1bf9031d6fd4f05b452693",
    vr.resource_paths("male", 1): "34c280773d04449eb62b92e64e4f87fa4fac11e0115e895e8ff43050aca849d0",
    vr.resource_paths("female"): "b7a700cddc5cabc31068675f020e1d4bba4c9cdda2847dfc6d9fbb692c8fe845",
    vr.resource_paths("male"): "71dec56941e491d49f05e81010c04cf41fb86a75bca28a6ce5984f75df062849",
}


def resource_pins(core):
    """Keep the legacy player model pinned for overlays on 0.14.0."""
    pins = dict(PINS)
    if core in vr.EXTERIOR_FUR_CORES:
        pins[vr.resource_paths("female", 1)] = "dcda618f72a979a26672062ab944c310004523af3158980457f7987b20f67eb3"
    return pins


def project(config, info, members, *, runtime_sha=None, core_version=vr.STATIC_CORE):
    """Read the serialized installer, including both choices and duplicate-source copies."""
    preview = runtime_sha is not None
    require(not preview or core_version in vr.PREVIEWS, "Unsupported static SE core")
    version, core = (vr.PREVIEWS[core_version], core_version) if preview else (vr.VR_VERSION, vr.CORE_VERSION)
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
    pins = resource_pins(core)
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
        if preview:
            require(f"CLAW {core} with both motion options off." in option.findtext("description", ""),
                    "Wrong VR installation instructions")
        alias, = option.findall("files/file")
        require(option.get("name") == f"{sex.capitalize()} player profile"
                and option.find("typeDescriptor/type").get("name") == "Optional"
                and alias.get("destination") == vr.LEGACY_ALIAS, "Incorrect player choice")
        projected = {f.get("destination"): f.get("source") for f in [*common, alias]}
        require(projected == {**shared, vr.LEGACY_ALIAS: shared[vr.resource_paths(sex, 1)]},
                "Missing, duplicate or misrouted VR file")
        profiles[sex] = {path: members[src]["sha256"] for path, src in projected.items()}
    return profiles


def check_player_assets(binary, core):
    """All preview DLLs share an SKSE version, but recognize different player meshes."""
    pins = resource_pins(core)
    for sex in vr.SEXES:
        for path in (vr.resource_paths(sex, 1), vr.resource_paths(sex)):
            require(pins[path].encode() in binary, f"VR runtime does not recognize {path}")


def runtime_metadata(path, core, *, contact_layout=None, minor=15):
    """Check the physical DLL for one VR package without loading the plugin."""
    pack.x64_dll(path)
    binary = path.read_bytes()
    check_player_assets(binary, core)
    # Both variants export the same edition and expose the Papyrus entry
    # points. Only the optional adapter embeds a layout and calls CBPC.
    layouts = set(re.findall(rb"CLAW\.VR\.[0-9a-f]{64}", binary))
    calls = (b"AttachColliderSphere", b"AttachColliderCapsule", b"DetachCollider")
    if contact_layout is None:
        require(not layouts and not any(call in binary for call in calls),
                "Expected VR Body without the optional CBPC adapter")
    else:
        markers = (*calls, b"GetContactNodes", b"BeginContactTransfer", b"AdvanceContacts",
                   b"ContactRigAbsent", b"BeginLoadedPlayerWorld")
        require(layouts == {contact_layout.encode()} and all(marker in binary for marker in markers),
                "Expected a VR contact build of CLAWDistribution for this layout")
    tools = open_tools(Path(__file__).with_name("package-distribution.py"))
    metadata = tools.pe_metadata(path)
    tools.check_edition(metadata, "VR")
    require(metadata["pluginName"] == "CLAWDistribution" and metadata["pluginVersionPacked"] == minor << 16,
            f"Expected CLAW 0.{minor}.0 VR")
    return metadata


def selection_pin(core):
    return PUBLIC_SELECTION if core in vr.MATCHED_CORES else STATIC_SELECTION


def static_selection(files, members, core=vr.STATIC_CORE):
    remaining = {path: members[src]["sha256"] for path, src in files.items() if path != vr.NATIVE}
    digest = sha256(json.dumps(remaining, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(digest == selection_pin(core), "Changed static SE resources")
    return digest


def static_core(archive, tool, folder, *, body=None):
    """Only the checked off/off selection can supply the VR base."""
    receipt = pack.read(archive.with_suffix(".json"))
    digest = pack.content(archive)["sha256"]
    require(receipt["version"] in vr.PREVIEWS and receipt["edition"] == "se"
            and receipt["sha256"] == digest, "Wrong static core archive or receipt")
    names = pack.archive_inventory(tool, archive)
    pack.seven(tool, "x", "-y", "-bd", f"-o{folder}", archive)
    members, actual = pack.tree(folder)
    require(actual == names and members == receipt["members"], "Core archive member mismatch")
    pack.check_installer(folder, members, receipt["changedMembers"])
    installer = ET.parse(folder / CONFIG)
    require(installer.findtext("moduleName", "").endswith(" " + receipt["version"]), "Stale core version")
    files = pack.install_selection(installer, members, ("off", "off"))
    require(files.get(vr.NATIVE) == pack.NATIVE and "CLAW.esp" in files and "Scripts/CLAWDistributionNative.pex" in files
            and not any(src.startswith("40 Motion/") for src in files.values()), "Expected static base resources")
    profile = pack.read(vr.ROOT.parent / "claw vr/resources/current-014-chest.json")
    for name, expected in profile["inputSha256"].items():
        require(members[files[f"{pack.MESH}/{name}"]]["sha256"] == expected, "VR world body or TRI mismatch")
    selection = static_selection(files, members, receipt["version"])
    if body is not None:
        # The installer may use a single archived member for both weight endpoints.
        body.mkdir()
        for name in profile["inputSha256"]:
            copyfile(folder / files[f"{pack.MESH}/{name}"], body / name)
    return {"sha256": digest, "version": receipt["version"], "replacedRuntime": members[pack.NATIVE]["sha256"],
            "motion": "off/off", "selectionSha256": selection}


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
            runtime_sha = pack.content(runtime)["sha256"]
            preview["staticCore"] = static_core(core, tool, Path(td) / "core")
            core_version = preview["staticCore"]["version"]
            preview["skseMetadata"] = runtime_metadata(runtime, core_version)
            version = vr.PREVIEWS[core_version]
            require(pack.read(resources / "install-manifest.json")["sourceVersion"] == core_version,
                    "The VR body and static core were built for different versions")
        receipt = vr.assemble(esp, resources, source, fixed_profile_fomod=True, release_candidate=True, runtime=runtime)
        with ZipFile(source) as contents:
            contents.extractall(stage)
        members, names = pack.tree(stage)
        require(receipt["payloadSha256"] == {n: row["sha256"] for n, row in members.items()},
                "Generated ZIP readback mismatch")
        pack.verify_archive(tool, stage, archive, checked, members, names)
        profiles = project(ET.parse(checked / CONFIG), ET.parse(checked / INFO), members, runtime_sha=runtime_sha,
                           core_version=core_version)
        if runtime is not None:
            notice = (checked / "shared" / vr.NOTICE).read_text(encoding="utf-8")
            require(f"Body {version}\n" in notice and f"CLAW {core_version} with both" in notice,
                    "Wrong VR setup notice")
            require(runtime_metadata(checked / "shared" / vr.NATIVE, core_version) == preview["skseMetadata"],
                    "VR DLL changed")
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
    parser.add_argument("--core", type=Path, help="SE archive with its matching JSON build receipt")
    args = parser.parse_args()
    path = args.out.with_suffix(".json")
    require(not path.exists(), "Choose a new receipt path")
    result = build(args.esp, args.resources, args.seven_zip, args.out, runtime=args.runtime, core=args.core)
    pack.write(path, result)
    print(json.dumps({key: result[key] for key in ("archive", "sha256", "bytes", "zipBytes")}))
