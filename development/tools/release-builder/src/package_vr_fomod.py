"""Combine the checked VR body and the optional CBPC runtime in one MO2 installer."""
import argparse
import json
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from package_vr import (CONFIG, INFO, pack, require, resource_pins, runtime_metadata,
                        static_core, vr)

HERE = Path(__file__).resolve().parent.parent
RECIPE = pack.read(HERE / "resources/vr-0.15.0.json")
VERSION = RECIPE["version"]
DOCS = vr.ROOT.parent / "claw vr/resources"
CONTACT_DOC = "Docs/CLAW-VR-Contacts.txt"
STANDARD = "Standard body"
CONTACTS = "CBPC touch detection"


def installer():
    """Reuse the fixed player mesh rules, but let only the physics choice supply a DLL."""
    shared = {name: "shared/" + name for name in (*resource_pins(VERSION), vr.NOTICE, vr.NATIVE)}
    aliases = {sex: shared[vr.resource_paths(sex, 1)] for sex in vr.SEXES}
    for sex in vr.SEXES:
        shared[vr.resource_paths(sex, 0)] = aliases[sex]
    xml = vr.fixed_profile_xml(shared, aliases, candidate=True, core_version=VERSION)
    config = ET.fromstring(xml[CONFIG])
    common = config.find("requiredInstallFiles")
    native, = (f for f in common if f.get("destination") == vr.NATIVE)
    common.remove(native)
    step = config.find("installSteps/installStep")
    step.set("name", "Werewolf body and physics")
    groups = step.find("optionalFileGroups")
    groups.find("group").set("name", "Player body")
    group = ET.SubElement(groups, "group", name="Physics", type="SelectExactlyOne")
    plugins = ET.SubElement(group, "plugins", order="Explicit")
    choices = [
        (STANDARD, "Recommended", "Use the first-person body and paws without CBPC. Keep the XP32 skeleton.",
         "standard", [vr.NATIVE]),
        (CONTACTS, "Optional",
         "Requires CBPC 1.7.2 for Skyrim VR. Install CBPC first. Enables touch events on your body and "
         "nearby werewolves for other mods. Enable CLAW - Physics.esp. Grabbing and haptics are separate.",
         "contacts", [*RECIPE["contacts"], CONTACT_DOC]),
    ]
    for title, kind, text, source, paths in choices:
        plugin = ET.SubElement(plugins, "plugin", name=title)
        ET.SubElement(plugin, "description").text = text
        files = ET.SubElement(plugin, "files")
        for path in paths:
            ET.SubElement(files, "file", source=f"{source}/{path}", destination=path, priority="0")
        ET.SubElement(ET.SubElement(plugin, "typeDescriptor"), "type", name=kind)
    info = ET.fromstring(xml[INFO])
    info.find("Description").text = (
        f"First-person werewolf body and paws for Skyrim VR with CLAW {VERSION}. "
        "Choose your player body and optional CBPC touch detection. Leave the SE motion options off."
    )
    for key, tree in ((CONFIG, config), (INFO, info)):
        ET.indent(tree)
        xml[key] = ET.tostring(tree, encoding="utf-8", xml_declaration=True) + b"\n"
    return xml


def project(config, members):
    """Check every installed destination against the independent release pins."""
    require([d.attrib for d in config.find("moduleDependencies")] ==
            [dict(file=n, state="Active") for n in ("CLAW.esp", "vrik.esp", "RaceMenu.esp")]
            and config.find("moduleDependencies").get("operator") == "And", "Wrong VR prerequisites")
    require(not config.findall(".//folder") and config.find("conditionalFileInstalls") is None,
            "Unexpected installation rule")
    player, physics = config.findall("installSteps/installStep/optionalFileGroups/group")
    require(all(g.get("type") == "SelectExactlyOne" for g in (player, physics)), "Require both choices")
    static = resource_pins(VERSION)
    for sex in vr.SEXES:
        static[vr.resource_paths(sex, 0)] = static[vr.resource_paths(sex, 1)]
    profiles, used = {}, {CONFIG, INFO}
    for sex, mesh in zip(vr.SEXES, player.findall("plugins/plugin"), strict=True):
        require(mesh.get("name") == f"{sex.capitalize()} player profile", "Incorrect body choice")
        for title, option in zip((STANDARD, CONTACTS), physics.findall("plugins/plugin"), strict=True):
            plain = title == STANDARD
            require(option.get("name") == title and option.find("typeDescriptor/type").get("name") ==
                    ("Recommended" if plain else "Optional"), "Incorrect physics choice or default")
            expected = {**static, vr.LEGACY_ALIAS: static[vr.resource_paths(sex, 1)],
                        vr.NOTICE: members["shared/" + vr.NOTICE]["sha256"]}
            if plain:
                expected[vr.NATIVE] = RECIPE["bodyDllSha256"]
            else:
                expected.update(RECIPE["contacts"])
                expected[CONTACT_DOC] = members["contacts/" + CONTACT_DOC]["sha256"]
            files = {}
            for entry in [*config.findall("requiredInstallFiles/file"), *mesh.findall("files/file"),
                          *option.findall("files/file")]:
                src, dst = entry.get("source"), entry.get("destination")
                require(src in members and dst not in files and set(entry.attrib) == {"source", "destination", "priority"},
                        f"Missing source, conflicting destination or implicit install for {dst}")
                used.add(src)
                files[dst] = members[src]["sha256"]
            require(files == expected, f"Wrong files for {sex} / {title}")
            profiles[sex + ("-standard" if plain else "-cbpc")] = files
    require(set(members) == used, "Unreferenced archive members")
    return profiles


def unpack(tool, archive, dest):
    names = pack.archive_inventory(tool, archive)
    pack.seven(tool, "x", "-y", "-bd", f"-o{dest}", archive)
    # ZIPs can omit directory entries. Only parents of listed members may be implicit.
    parents = {parent.as_posix() for n in names for parent in pack.relative(n).parents if parent.parts}
    require(pack.tree(dest)[1] == names | parents, "Incomplete input archive")
    return dest


def copy_inputs(stage, body, contacts):
    """Only approved runtime files cross from the component builds into the installer."""
    for root, prefix, pins in ((body, "shared", resource_pins(VERSION)),
                               (body, "standard", {vr.NATIVE: RECIPE["bodyDllSha256"]}),
                               (contacts, "contacts", RECIPE["contacts"])):
        for path, digest in pins.items():
            src = root / pack.relative(path)
            require(pack.content(src)["sha256"] == digest, "Changed VR input " + path)
            dst = stage / prefix / path
            dst.parent.mkdir(parents=True, exist_ok=True)
            copyfile(src, dst)
    notice = (DOCS / "CLAW-VR-015.txt").read_text(encoding="utf-8")
    text = notice.replace("@VR_VERSION@", VERSION).replace("@SE_VERSION@", VERSION)
    for path, data in {**installer(), "shared/" + vr.NOTICE: text.encode(),
                       "contacts/" + CONTACT_DOC: (DOCS / "CLAW-VR-Contacts.txt").read_text(encoding="utf-8").encode()}.items():
        dst = stage / path
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)


def build(core, body, contacts, tool, output):
    receipt = output.with_suffix(".json")
    require(output.name == f"CLAW-VR-{VERSION}.7z" and not output.exists() and not receipt.exists(),
            "Choose a fresh output directory and the release filename")
    require(pack.content(core)["sha256"] == RECIPE["coreSha256"], "Wrong CLAW base")
    with TemporaryDirectory(dir=output.parent) as tmp:
        base = Path(tmp)
        source = static_core(core, tool, base / "core")
        require(source["version"] == VERSION, "Wrong CLAW version")
        body_data = unpack(tool, body, base / "body") / "shared"
        contact_data = contacts if contacts.is_dir() else unpack(tool, contacts, base / "contacts")
        stage, archive, checked = base / "stage", base / "candidate.7z", base / "readback"
        copy_inputs(stage, body_data, contact_data)
        members, names = pack.tree(stage)
        pack.verify_archive(tool, stage, archive, checked, members, names)
        profiles = project(ET.parse(checked / CONFIG).getroot(), members)
        standard = runtime_metadata(checked / "standard" / vr.NATIVE, VERSION)
        cbpc = runtime_metadata(checked / "contacts" / vr.NATIVE, VERSION, contact_layout=RECIPE["layout"])
        require(cbpc == standard, "Incompatible SKSE metadata")
        record = vr.verify_record(checked / "shared" / vr.ADDON, frozenset(vr.SEXES))
        report = dict(archive=output.name, version=VERSION, staticCore=source, skseMetadata=standard,
                      members=members, installedSha256=profiles, record=record, sevenZip=pack.content(tool),
                      includesCBPCProfile=True, contactLayout=RECIPE["layout"], playerFSMP=False,
                      gameQualified=False, **pack.content(archive))
        archive.rename(output)
        pack.write(receipt, report)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for flag in ("core", "body", "contacts", "seven-zip", "out"):
        cli.add_argument("--" + flag, type=Path, required=True)
    args = cli.parse_args()
    result = build(*(p.resolve() for p in (args.core, args.body, args.contacts, args.seven_zip, args.out)))
    print(json.dumps({k: result[k] for k in ("archive", "sha256", "bytes")}))
