"""Build the matched 0.16.0 pair. One Form 44 ESP per archive, one install for both player sexes."""
import argparse
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from shutil import copyfile
import struct
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from package_vr_fomod import (CONFIG, INFO, CONTACT_DOC, CONTACTS, STANDARD, RECIPE, pack, resource_pins,
                              runtime_metadata, unpack, vr)
from plugins_016 import verify_plugin, CORE, wiring, OBODY, require

VERSION = "0.16.0"
BASES = {"SE": ("CLAW-0.15.0-SE.7z", RECIPE["coreSha256"]),
         "VR": ("CLAW-VR-0.15.0.7z", "ce341244148cd8efefb5f359918c895c6d0c2c91b1c01d11f514e0a3a7139432")}
PLUGINS = {CORE: "3c149d6f1a359a33ba8f5a3d853f39c2c0822ac94d7d76c8a30b9fabe33c69d2",
           vr.ADDON: "905c0ab04d14dff076261f13defc8e81b0af23835fece92d7434ce161397d14c"}
SEQUENCE = "SEQ/CLAW - VR Body.seq"
PLAYER_TEMPLATE = "48cc37cae134a3dbdfa97ec6c2047fbb1d3db5b34e6647e232ff4e96d2dcad0c"
SCRIPTS = {k for k in RECIPE["contacts"] if k.startswith("Scripts/")}
CONTACT_FILES = {k: v for k, v in RECIPE["contacts"].items() if k.endswith((".txt", ".nif"))}
SKELETON = "Meshes/Actors/WerewolfBeast/Character Assets/skeleton.nif"
ORIGINAL_RIG = CONTACT_FILES[SKELETON]
CONTACT_FILES[SKELETON] = "356db164c10b90e4064c3721d5ad369f1319b46b50245ef8a43da626a55b5161"


def fix_paw_aliases(path):
    # Only the fifteen childless left finger aliases, never the weighted RF nodes.
    data = path.read_bytes()
    require(sha256(data).hexdigest() == ORIGINAL_RIG, "Unexpected contact skeleton")
    for digit in range(5):
        for joint in range(3):
            name = f"NPC L Finger{digit}{joint} [LF{digit}{joint}]".encode()
            require(data.count(name) == 1, "Missing or ambiguous finger alias")
            data = data.replace(name, name.replace(b"[LF", b"[XF"))
    require(sha256(data).hexdigest() == CONTACT_FILES[SKELETON], "Unexpected rig change")
    path.write_bytes(data)


MOTION = "SKSE/Plugins/CBPCMasterConfig_CLAWVRMotion.txt"
# Use the player's CBPC Breast preset. Only these bones carry first-person chest weights.
MOTION_DATA = ("[ConfigMap]\n" + "".join(
    f"NPC {side} Breast P1=Breast=IsRaceFormId(Skyrim.esm|0CDD84) AND IsFemale()\n"
    for side in ("L", "R"))).encode("ascii")
COATS = "00 Base/SKSE/Plugins/CLAW/"


def refresh(path):
    data = path.read_text(encoding="utf-8")
    if path.name == "README.md":
        data = data.replace("The werewolf chest now belongs to the torso. Head visibility can change\n"
                            "independently of the chest. Skin tone\n"
                            "influences the body coat. Hair colour influences the head and fur.",
                            "Werewolves with similar skin and hair colours can now have different markings.\n"
                            "Skin tone guides the body coat. Hair colour guides the head and fur.\n"
                            "CLAW keeps the same markings for the same saved character and colours.\n"
                            "Automatic markings can change once when upgrading from the older palette.")
        data = data.replace("**Use OBody presets for wild werewolves** requires OBody and its dependencies.\n"
                            "Leave this option unchecked to use the available parameters for those actors.",
                            "If you use OBody NG, CLAW automatically asks it for presets for eligible wild\n"
                            "werewolves. OBody keeps control of exclusions and existing assignments.\n"
                            "OBody is optional. Enable only CLAW.esp for the core. If your save uses the old\n"
                            "separate integration plugin, keep that profile and use a fresh save for this version.")
        data = data.replace("In 0.15.0 the belly and chest settle more gently after movement. "
                            "The resting shape and the amount of sag are unchanged.",
                            "With FSMP enabled, side-to-side movement settles sooner after a stop or turn.\n"
                            "Each effect uses a complete body selected at startup. Resting sag is unchanged.")
    elif path.name == "CLAW-VR.txt":
        data = data.replace("Select the sex of the player in this profile.",
                            "CLAW selects the body from your current character at each transformation.")
        data = data.replace("The player mesh\n1stperson_werewolf_hands.nif and SKSE/Plugins/CLAWDistribution.dll must\n"
                            "both come from VR Body for the basic setup.",
                            "Let VR Body supply 1stperson_werewolf_hands.nif,\n"
                            "SKSE/Plugins/CLAWDistribution.dll and its FirstPerson meshes.")
        data = data.replace("Enable\nCLAW - Physics.esp. ", "").replace("changing either option", "changing physics")
        data = data.replace("To change sex, close the game and reinstall with the matching option.",
                            "Keep old profiles intact. Start fresh if your save used the separate contact plugin.")
        data = data.replace("The view follows shoulder height.", "CLAW respects the VRIK height lock setting.")
    elif path.name == "CLAW-VR-Contacts.txt":
        data = data.replace("Enable CLAW - Physics.esp and CLAW - VR Body.esp.", "Enable CLAW - VR Body.esp.")
    data = data.replace("0.15.0", VERSION).replace("CBPC 1.7.2 VR", "CBPC for Skyrim VR")
    data = data.replace("It adds no vibration, grabbing or bounce.", "Female werewolves use your CBPC Breast settings. No vibration or grabbing.")
    data = data.replace("Choose your player body and optional CBPC touch detection.",
                        "One installation for male and female players. Optional CBPC touch detection.")
    require(VERSION in data and "0.15.0" not in data and "CLAW - Physics.esp" not in data, path.name)
    path.write_text(data, encoding="utf-8", newline="\n")


def installer(stage, core):
    path = stage / CONFIG
    tree = ET.parse(path)
    root = tree.getroot()
    if core:
        steps = root.find("installSteps")
        old, = steps.findall("installStep[@name='Wild werewolves']")
        steps.remove(old)
        title = root.find("moduleName")
        title.text = title.text.replace("0.15.0", VERSION)
        hint = root.find(".//plugin[@name='Required human morph linkage']/description")
        hint.text += " Eligible wild werewolves get presets automatically if you use OBody NG."
        require(len(steps) == 4 and not root.findall(".//fileDependency[@file='OBody.esp']"), "Unexpected OBody gate")
    else:
        groups = root.find("installSteps/installStep/optionalFileGroups")
        groups.remove(groups.find("group[@name='Player body']"))
        required = root.find("requiredInstallFiles")
        for name in sorted({SEQUENCE, *SCRIPTS, vr.LEGACY_ALIAS}):
            ET.SubElement(required, "file", source="shared/"+name, destination=name, priority="0")
        standard, contacts = groups.findall("group/plugins/plugin")
        standard.find("description").text = ("Use the player body and paws without CBPC. Both sexes are included. "
                                             "Keep the XP32 skeleton and turn off both SE motion options in CLAW.")
        contacts.find("description").text = ("Both sexes are included. Install CBPC for VR first. Female werewolves use your CBPC breast physics. "
                                             "Other mods can receive touch events on you and nearby werewolves. "
                                             "Grabbing and haptics are separate.")
        files = contacts.find("files")
        for entry in list(files):
            if entry.get("destination") not in {*CONTACT_FILES, CONTACT_DOC, vr.NATIVE}:
                files.remove(entry)
        ET.SubElement(files, "file", source="contacts/" + MOTION, destination=MOTION, priority="0")
    ET.register_namespace("xsi", "http://www.w3.org/2001/XMLSchema-instance")
    ET.indent(tree, space="  ")
    tree.write(path, xml_declaration=True, encoding="utf-8")


def project_vr(config, members):
    require(config.find("moduleDependencies").get("operator") == "And" and
            [d.attrib for d in config.find("moduleDependencies")] ==
            [dict(file=n, state="Active") for n in (CORE, "vrik.esp", "RaceMenu.esp")]
            and not config.findall(".//folder") and config.find("conditionalFileInstalls") is None, "VR prerequisites")
    group, = config.findall("installSteps/installStep/optionalFileGroups/group")
    require(group.attrib == {"name": "Physics", "type": "SelectExactlyOne"}, "Unexpected VR option")
    static = resource_pins(RECIPE["version"])
    static[vr.ADDON] = PLUGINS[vr.ADDON]
    static[vr.LEGACY_ALIAS] = PLAYER_TEMPLATE
    for sex in vr.SEXES:
        static[vr.resource_paths(sex, 0)] = static[vr.resource_paths(sex, 1)]
    for name in {*SCRIPTS, SEQUENCE, vr.NOTICE}:
        static[name] = members["shared/" + name]["sha256"]
    profiles, used = {}, {CONFIG, INFO}
    for title, option in zip((STANDARD, CONTACTS), group.findall("plugins/plugin"), strict=True):
        plain = title == STANDARD
        require(option.get("name") == title and option.find("typeDescriptor/type").get("name") ==
                ("Recommended" if plain else "Optional"), "Wrong physics choice or default")
        prefix = "standard/" if plain else "contacts/"
        expected = {**static, vr.NATIVE: members[prefix + vr.NATIVE]["sha256"]}
        if not plain:
            expected.update(CONTACT_FILES)
            expected[MOTION] = sha256(MOTION_DATA).hexdigest()
            expected[CONTACT_DOC] = members["contacts/" + CONTACT_DOC]["sha256"]
        files = {}
        for entry in [*config.findall("requiredInstallFiles/file"), *option.findall("files/file")]:
            src, dst = entry.get("source"), entry.get("destination")
            require(src in members and dst not in files and set(entry.attrib) == {"source", "destination", "priority"},
                    f"Missing source or conflicting destination {dst}")
            used.add(src)
            files[dst] = members[src]["sha256"]
        require(files == expected, f"Unexpected files for {title}")
        profiles["standard" if plain else "cbpc"] = files
    require(set(members) == used, "Unreferenced VR members")
    return profiles


def check_vr(stage, members):
    standard = stage / "standard" / vr.NATIVE
    contacts = stage / "contacts" / vr.NATIVE
    meta = runtime_metadata(standard, RECIPE["version"], minor=16)
    require(runtime_metadata(contacts, RECIPE["version"], contact_layout=RECIPE["layout"], minor=16) == meta,
            "Mismatched VR exports")
    require(all(PLAYER_TEMPLATE.encode() in file.read_bytes() for file in (standard, contacts)),
            "VR runtime does not recognize the installed player template")
    require(b"incompatible CBPCPluginScript API" in contacts.read_bytes(),
            "Missing CBPC API check")
    profiles = project_vr(ET.parse(stage / CONFIG).getroot(), members)
    return dict(skseMetadata=meta, installedSha256=profiles, contactLayout=RECIPE["layout"])


def settle_xml(data, male):
    """Retain all vertical, angular and coupling terms from the 0.15.0 input."""
    rig = ET.fromstring(data)
    for joint in rig.findall("generic-constraint"):
        spring = joint.find("linearStiffness")
        if float(spring.get("x")) == 0:
            continue
        node = joint.get("bodyB")
        damping = "0.9"
        if not male and node == "CLAW Belly Motion":
            spring.attrib.update(x="15.0", y="17.0")
            damping = "0.85"
        elif node == "CLAW Belly Lower Motion":
            damping = "0.8"
        else:
            require(node in (("CLAW Belly Motion",) if male else ("NPC L Breast P1", "NPC R Breast P1")),
                    f"Unexpected horizontal spring {node}")
        joint.find("linearDamping").attrib.update(x=damping, y=damping)
    return ET.tostring(rig, encoding="utf-8", xml_declaration=True) + b"\n"


def settle_motion(stage, reader):
    pins = {p["dampedXml"]: p for p in pack.read(pack.STOCK / "ROUTE-PINS.json") if "settledXml" in p}
    binary = reader.read_bytes()
    changed = set()
    for path in (stage / "40 Motion").rglob("*.xml"):
        data = path.read_bytes()
        route = pins.pop(sha256(data).hexdigest(), None)
        require(route, f"Unexpected or repeated 0.15.0 motion profile {path.name}")
        tuned = settle_xml(data, route["male"])
        digest = sha256(tuned).hexdigest()
        require(digest == route["settledXml"] and digest.encode("ascii") in binary,
                f"Missing reviewed XML or compiled reader route for {path.name}")
        path.write_bytes(tuned)
        changed.add(path.relative_to(stage).as_posix())
    require(len(changed) == 4 and not pins, "Incomplete horizontal motion profiles")
    return changed


def assemble(stage, parent, core, plugins, binaries):
    mod, prefix = (CORE, "00 Base/") if core else (vr.ADDON, "shared/")
    script_prefix = "10 Native/" if core else prefix
    start = verify_plugin(plugins / mod)
    seq = "SEQ/" + Path(mod).with_suffix(".seq").name
    require((plugins / Path(seq).name).read_bytes() == struct.pack("<I", start), "Wrong quest startup record")
    new = {prefix + mod: plugins / mod, script_prefix + seq: plugins / Path(seq).name}
    if core:
        new[COATS + "CoatMapping.xml"] = pack.MAIN / "resources/appearance/CoatMapping.xml"
        reader = binaries / "Reader"
        new[pack.READER] = reader / "Release" / "CLAWStockFsmpMatrixReader.dll"
        require(pack.content(new[pack.READER])["sha256"] == pack.read(reader / "BUILD.json")["sha256"],
                "Reader build receipt mismatch")
        removed = {"30 OBody Source/" + OBODY["PLUGIN"], "30 OBody Source/Scripts/CLAWOBodySourceHost.pex"}
        scripts = {"Scripts/CLAWOBodySourceHost.pex", "Scripts/CLAWDistributionNative.pex"}
        dlls = {pack.NATIVE: "SE"}
    else:
        removed = {"contacts/" + path for path in {*SCRIPTS, wiring.PLUGIN, "SEQ/CLAW - Physics.seq"}}
        scripts = SCRIPTS
        dlls = {"standard/" + vr.NATIVE: "VR", "contacts/" + vr.NATIVE: "Contacts"}
    for name in scripts:
        new[script_prefix + name] = plugins / name
    for dest, build_name in dlls.items():
        new[dest] = binaries / build_name / "CLAWDistribution.dll"
    old, _ = pack.tree(parent)
    require(removed <= old.keys(), "Missing expected inputs")
    for name in sorted((old.keys() - removed) | new.keys()):
        dst = stage / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        copyfile(new.get(name, parent / name), dst)
    if core:
        generated = settle_motion(stage, stage / pack.READER)
    else:
        import player_mesh
        # The fixed VR path is shared by both installs. Keep the two ARMA
        # endpoints intact for the engine and for model identity checks.
        path = "shared/" + vr.LEGACY_ALIAS
        template = stage / path
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_bytes(player_mesh.build(*[
            (stage / "shared" / vr.resource_paths(sex, 1)).read_bytes() for sex in ("male", "female")
        ]))
        require(pack.content(template)["sha256"] == PLAYER_TEMPLATE, "Player body template changed")
        (stage / "contacts" / MOTION).write_bytes(MOTION_DATA)
        fix_paw_aliases(stage / 'contacts' / SKELETON)
        generated = {path, 'contacts/' + SKELETON, 'contacts/' + MOTION}
    installer(stage, core)
    docs = [INFO, *(["README.md"] if core else ["shared/" + vr.NOTICE, "contacts/" + CONTACT_DOC])]
    for path in docs:
        refresh(stage / path)
    members, names = pack.tree(stage)
    changed = {k: v for k, v in members.items() if v != old.get(k)}
    require(old.keys() - members.keys() == removed and changed.keys() <= new.keys() | set(docs) | {CONFIG} | generated,
            "Unexpected package change")
    require([k for k in members if k.lower().endswith((".esp", ".esm", ".esl"))] == [prefix + mod]
            and members[prefix+mod]["sha256"] == PLUGINS[mod], "Unexpected plugin")
    require(ET.parse(stage / INFO).findtext("Version") == VERSION, "Wrong installer version")
    if core:
        audit = run_path(str(Path(__file__).with_name("package-source-build.py")))["audit_external_coats"]
        audit({COATS + name: (stage / COATS / name).read_bytes() for name in ("CoatMapping.xml", "CoatLibrary.xml")})
        routes = pack.check_installer(stage, members, members, host_member=None)
        pack.check_reader_routes(routes, members, core_minor=16)
        metadata = pack.check_rc_binaries(stage / pack.NATIVE, stage / pack.READER, core_minor=16)
        extra = dict(skseMetadata=metadata, motionRoutes=routes)
    else:
        extra = check_vr(stage, members)
    return members, names, dict(changedMembers=changed, removedMembers=sorted(removed), **extra)


def build(edition, base, plugins, binaries, tool, output):
    core = edition == "SE"
    source, digest = BASES[edition]
    require(pack.content(base / source)["sha256"] == digest, "Wrong parent archive")
    archive = output / ("CLAW-0.16.0-SE.7z" if core else "CLAW-VR-0.16.0.7z")
    receipt = archive.with_suffix(".json")
    require(not archive.exists() and not receipt.exists(), "Fresh archive and receipt required")
    with TemporaryDirectory(dir=output) as temp:
        tmp = Path(temp)
        parent = unpack(tool, base / source, tmp / "parent")
        stage = tmp / "stage"
        members, names, extra = assemble(stage, parent, core, plugins, binaries)
        if not core:
            extra["coreSha256"] = pack.content(output / "CLAW-0.16.0-SE.7z")["sha256"]
        built = tmp / "candidate.7z"
        pack.verify_archive(tool, stage, built, tmp / "checked", members, names)
        report = dict(archive=archive.name, edition=edition.lower(), version=VERSION, parentSha256=digest,
                      members=members, gameQualified=False, **extra, **pack.content(built))
        built.rename(archive)
        pack.write(receipt, report)
        print(report["sha256"], archive.name, len(members), "files", flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for flag in ("base", "plugins", "binaries", "seven-zip", "out"):
        cli.add_argument("--" + flag, type=Path, required=True)
    args = cli.parse_args()
    args.out.mkdir(parents=True)
    for edition in BASES:
        build(edition, args.base.resolve(), args.plugins.resolve(), args.binaries.resolve(),
              args.seven_zip.resolve(strict=True), args.out.resolve())
