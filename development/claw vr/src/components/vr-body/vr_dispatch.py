"""Build a VR-only werewolf armor addon from CLAW's existing authored record."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parents[4] / "claw"
sys.path[:0] = [str(ROOT / "src/python/vr"), str(ROOT / "src/python/build-tools")]
BASE = ROOT / "resources/plugins/CLAW"
ADDON = "CLAW - VR Body.esp"
VR_NAME = "CLAW - VR Werewolf Body"
VR_VERSION = "0.5.0-rc3"
CORE_VERSION = "0.14.0-rc3"
PREVIEW_VERSION = "0.15.0-dev.1"
STATIC_CORE = "0.14.0"
MOTION_CORE = "0.15.0-dev.1"
MATCHED_CORES = ("0.15.0-rc1", "0.15.0")
PREVIEWS = {STATIC_CORE: PREVIEW_VERSION, MOTION_CORE: "0.15.0-dev.3", **{v: v for v in MATCHED_CORES}}
EXTERIOR_FUR_CORES = frozenset((MOTION_CORE, *MATCHED_CORES))
SPLIT_CORES = frozenset(("0.14.0-dev", *PREVIEWS))
NATIVE = "SKSE/Plugins/CLAWDistribution.dll"
NOTICE = "Docs/CLAW-VR.txt"
ARMATURE = "NakedTorsoWerewolfBeast - 0CDD87_Skyrim.esm.yaml"
NAMESPACE = "Meshes/Actors/WerewolfBeast/CLAW/FirstPerson"
SEXES = ("male", "female")
STOCK_FIRST_PERSON = {
    "male": r"Actors\Character\Character Assets\1stPersonMaleBody_1.NIF",
    "female": r"Actors\Character\Character Assets\1stPersonFemaleBody_1.nif",
}
LEGACY_ALIAS = "Meshes/Actors/character/character assets/1stperson_werewolf_hands.nif"
FIXED_PROFILE_NAME = "CLAW VR Body - Fixed Profile Diagnostic"
TAIL_REVIEW_NAME = "CLAW VR Body 0.5.0 - Inherited Tail Review"
CORE_0110_SHA256 = "1bfbe17b1b3836dbdd6bfa7db98d26141165c3d92ca75c22d48f999e67e3a7eb"
COLLISION_BLOCKS = {"NiCollisionData", "NiCollisionObject", "NiCollisionSwitch", "RootCollisionNode"}
FSMP_HOOK = b"hdt skinned mesh physics object"


def resource_paths(sex, endpoint=None):
    if sex not in SEXES or (endpoint is not None and (type(endpoint) is not int or endpoint not in (0, 1))):
        raise ValueError("Explicit sex and endpoint0/1 required")
    base = f"{NAMESPACE}/{sex}"
    return f"{base}/Body.tri" if endpoint is None else f"{base}/Body_{endpoint}.nif"


def armor_path(sex):
    return resource_paths(sex, 1).removeprefix("Meshes/").replace("/", "\\")


def bodytri_path(sex):
    return resource_paths(sex).removeprefix("Meshes/").replace("/", "\\").lower()


def resource_layout(manifest):
    """Accept only the authored first-person assets emitted by the body builder."""
    expected = {resource_paths(sex, endpoint) for sex in SEXES for endpoint in (None, 0, 1)}
    if (not isinstance(manifest, dict) or type(manifest.get("schemaVersion")) is not int or manifest["schemaVersion"] != 1
            or manifest.get("component") != "CLAW/vr-body"
            or any(manifest.get(field) != [] for field in ("worldOverrides", "skeletonFiles", "textureFiles"))):
        raise ValueError("Expected the independent CLAW first-person resource manifest")
    files = manifest.get("files")
    if (not isinstance(files, dict) or set(files) != expected
            or any(not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha) for sha in files.values())):
        raise ValueError("Expected the six checked first-person asset paths and hashes")
    return files


def require_static_nif(data, *, expected_sex=None, expected_tri=None):
    """Check static resources and, for packaged bodies, their actual shape TRI links."""
    from player_only_materials import Reader, container

    _, middle, types, indices, blocks, _ = container(data)
    reader = Reader(middle)
    count, _ = reader.unpack("<II")
    strings = [reader.string() for _ in range(count)]
    bodytri_blocks, shape_blocks = set(), []
    if expected_sex is not None:
        expected_tri = bodytri_path(expected_sex)
    expected_tri = expected_tri.encode("ascii") if expected_tri is not None else None
    for index, (kind_index, block) in enumerate(zip(indices, blocks, strict=True)):
        kind = types[kind_index]
        if kind.casefold().startswith("bhk") or kind in COLLISION_BLOCKS:
            raise ValueError(f"Static VR body contains collision block {kind}")
        if kind == "NiStringExtraData":
            if len(block) != 8:
                raise ValueError("Unsupported VR body string extra")
            name, value = struct.unpack("<II", block)
            if max(name, value) >= len(strings):
                raise ValueError("Invalid VR body string extra index")
            if strings[name].strip().lower() == FSMP_HOOK:
                raise ValueError("Static VR body contains an FSMP binding")
            if expected_tri is not None and strings[name] == b"BODYTRI":
                if strings[value] != expected_tri:
                    label = "namespaced Body.tri" if expected_sex is not None else "declared TRI"
                    raise ValueError("VR BODYTRI must name its own sex's " + label)
                bodytri_blocks.add(index)
        if expected_tri is not None and kind.endswith(("TriShape", "TriStrips")):
            shape_blocks.append(block)
    if expected_tri is not None:
        if not shape_blocks:
            raise ValueError("First-person NIF must contain shapes with a BODYTRI link")
        for block in shape_blocks:
            shape = Reader(block)
            _, count = shape.unpack("<II")  # NiObjectNET name and extra-data count.
            refs = shape.unpack(f"<{count}I")
            if any(ref >= len(blocks) for ref in refs) or sum(ref in bodytri_blocks for ref in refs) != 1:
                raise ValueError("First-person shape must link exactly one same-sex BODYTRI block")


def fixed_profile_xml(shared, alternatives, tail_alternatives=None, *, chest_preview=False, candidate=False,
                      core_version=STATIC_CORE):
    def encode(root):
        ET.indent(root)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"

    preview = NATIVE in shared
    if preview and not candidate:
        raise ValueError("VR runtime requires the reviewed fixed profile")
    if preview and core_version not in PREVIEWS:
        raise ValueError("Unsupported static SE core")
    config = ET.Element("config", {
        "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
        "xsi:noNamespaceSchemaLocation": "http://qconsulting.ca/fo3/ModConfig5.0.xsd",
    })
    name = FIXED_PROFILE_NAME if tail_alternatives is None else TAIL_REVIEW_NAME
    if candidate:
        if chest_preview or tail_alternatives is not None:
            raise ValueError("The VR candidate supports only the static player mesh")
        name = VR_NAME
    elif chest_preview:
        name = "CLAW - VR Werewolf Body (0.14 core preview)"
    ET.SubElement(config, "moduleName").text = name
    dependencies = ET.SubElement(config, "moduleDependencies", operator="And")
    ET.SubElement(dependencies, "fileDependency", file="CLAW.esp", state="Active")
    ET.SubElement(dependencies, "fileDependency", file="vrik.esp", state="Active")
    if candidate:
        ET.SubElement(dependencies, "fileDependency", file="RaceMenu.esp", state="Active")
    required = ET.SubElement(config, "requiredInstallFiles")
    for destination, source in shared.items():
        ET.SubElement(required, "file", source=source, destination=destination, priority="0")
    steps = ET.SubElement(config, "installSteps", order="Explicit")
    step = ET.SubElement(steps, "installStep", name="Choose the player mesh for this MO2 profile")
    groups = ET.SubElement(step, "optionalFileGroups", order="Explicit")
    group = ET.SubElement(groups, "group", name="Fixed legacy mesh for this profile", type="SelectExactlyOne")
    plugins = ET.SubElement(group, "plugins", order="Explicit")
    for sex, source in alternatives.items():
        plugin = ET.SubElement(plugins, "plugin", name=f"{sex.capitalize()} player profile")
        description = ET.SubElement(plugin, "description")
        description.text = (
            f"Close Skyrim VR first. Use the fixed {sex} player mesh in a disposable MO2 test profile. "
            "Reinstall and restart to switch."
        )
        if preview and core_version in MATCHED_CORES:
            description.text = (
                f"See your {sex} werewolf body and paws in first person. "
                f"Use CLAW {core_version} with both motion options off. "
                "Load VR Body after the core. Close Skyrim VR and reinstall to change player sex."
            )
        elif preview:
            description.text = (
                f"Private test for a {sex} player. Use CLAW {core_version} with both motion options off. "
                "The VR add-on must win both the player mesh and CLAWDistribution.dll conflicts. "
                "Close Skyrim VR and reinstall before switching player sex."
            )
        elif candidate:
            description.text = (
                f"Choose this for a {sex} character. Requires CLAW {CORE_VERSION}, VRIK, RaceMenu VR "
                "and the XP32 werewolf skeleton. Close Skyrim VR and reinstall to switch player sex. "
                "NPCs keep the core body paths. See Docs/CLAW-VR.txt for setup."
            )
        elif chest_preview:
            description.text += " Requires the CLAW 0.14.0-dev Core Preview and VRIK."
        if tail_alternatives is None:
            files = ET.SubElement(plugin, "files")
            ET.SubElement(files, "file", source=source, destination=LEGACY_ALIAS, priority="0")
        else:
            flags = ET.SubElement(plugin, "conditionFlags")
            ET.SubElement(flags, "flag", name="playerSex").text = sex
        descriptor = ET.SubElement(plugin, "typeDescriptor")
        ET.SubElement(descriptor, "type", name="Optional")

    if tail_alternatives is not None:
        add_tail_choice(config, groups, alternatives, tail_alternatives)

    info = ET.Element("fomod")
    ET.SubElement(info, "Name").text = name
    if preview:
        ET.SubElement(info, "Version").text = PREVIEWS[core_version]
        description = ET.SubElement(info, "Description")
        if core_version in MATCHED_CORES:
            description.text = (
                f"First-person werewolf body and paws for Skyrim VR with CLAW {core_version}. "
                "Pick the player's sex. Leave both SE motion options off. VR Contacts is optional."
            )
        else:
            description.text = (
                f"Private Skyrim VR preview for the static resources of CLAW {core_version}. "
                "Includes a VR-only runtime. Leave both SE motion options off. Headset verification pending."
            )
    elif candidate:
        ET.SubElement(info, "Version").text = VR_VERSION
        ET.SubElement(info, "Description").text = (
            f"First-person werewolf body for Skyrim VR with CLAW {CORE_VERSION}. "
            "Choose the player mesh for this profile. Player FSMP is disabled."
        )
    elif chest_preview:
        ET.SubElement(info, "Version").text = "0.5.0-dev"
        ET.SubElement(info, "Description").text = (
            "Static first-person body diagnostic for the matching CLAW 0.14 core preview and VRIK. "
            "Use a disposable Skyrim VR test profile."
        )
    elif tail_alternatives is None:
        ET.SubElement(info, "Version").text = "Diagnostic"
        ET.SubElement(info, "Description").text = "Private CLAW diagnostic for a disposable MO2 Skyrim VR profile."
    else:
        ET.SubElement(info, "Version").text = "0.5.0"
        ET.SubElement(info, "Description").text = (
            "VR body review with an experimental tail option for the Faster HDT-SMP selection in CLAW 0.11.0."
        )
    return {"fomod/ModuleConfig.xml": encode(config), "fomod/info.xml": encode(info)}


def add_tail_choice(config, groups, static, tail):
    group = ET.SubElement(groups, "group", name="VR player tail motion", type="SelectExactlyOne")
    plugins = ET.SubElement(group, "plugins", order="Explicit")
    patterns = ET.SubElement(ET.SubElement(config, "conditionalFileInstalls"), "patterns")
    for mode, label, description, alternatives, choice_type in (
        ("static", "Static VR player tail", "No Faster HDT-SMP attachment on the VR player mesh.",
         static, "Recommended"),
        ("inherited", "Inherit CLAW 0.11.0 tail motion (experimental)",
         "Install Faster HDT-SMP for Skyrim VR and select Faster HDT-SMP in the original CLAW 0.11.0 installer. "
         "Use the static option with any other core selection or version. This option has not passed the paired "
         "in-game motion test.", tail, "Optional"),
    ):
        plugin = ET.SubElement(plugins, "plugin", name=label)
        ET.SubElement(plugin, "description").text = description
        flags = ET.SubElement(plugin, "conditionFlags")
        ET.SubElement(flags, "flag", name="playerTail").text = mode
        ET.SubElement(ET.SubElement(plugin, "typeDescriptor"), "type", name=choice_type)
        for sex, source in alternatives.items():
            pattern = ET.SubElement(patterns, "pattern")
            dependencies = ET.SubElement(pattern, "dependencies", operator="And")
            ET.SubElement(dependencies, "flagDependency", flag="playerSex", value=sex)
            ET.SubElement(dependencies, "flagDependency", flag="playerTail", value=mode)
            files = ET.SubElement(pattern, "files")
            ET.SubElement(files, "file", source=source, destination=LEGACY_ALIAS, priority="0")


def certified_tail_xml(core_archive):
    """Admit the released 0.11.0 Faster HDT-SMP tail paths."""
    from body_resource import sha256

    with core_archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != CORE_0110_SHA256:
            raise ValueError("Inherited tail requires the exact released CLAW 0.11.0 archive")
        with zipfile.ZipFile(stream) as core:
            routes = {}
            expected = [f"TailBone{index:02d}" for index in range(1, 6)]
            for sex in SEXES:
                xml = f"SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWMotion{sex.title()}.xml"
                rig = ET.fromstring(core.read(f"40 Motion/FSMP/{xml}"))
                if ([bone.get("bodyB") for bone in rig.findall("generic-constraint")] != expected
                        or any(node.tag not in {"bone", "generic-constraint"} for node in rig)):
                    raise ValueError("Expected only the five released CLAW tail constraints")
                routes[sex] = xml
    if sha256(core_archive) != digest:
        raise ValueError("CLAW 0.11.0 archive changed during validation")
    return routes


def assemble(esp, resource_candidate, archive, *, fixed_profile_fomod=False, inherit_tail_from=None,
             release_candidate=False, runtime=None):
    from body_resource import read_json, sha256

    if inherit_tail_from is not None and not fixed_profile_fomod:
        raise ValueError("--inherit-tail-from-claw-0110 requires --fixed-profile-fomod")
    candidate = Path(resource_candidate).resolve(strict=True)
    manifest = candidate / "install-manifest.json"
    manifest_sha = sha256(manifest)
    body_manifest = read_json(manifest)
    files = resource_layout(body_manifest)
    version = body_manifest.get("sourceVersion")
    if version in PREVIEWS and runtime is None:
        raise ValueError(f"The {version} SE body requires the matching VR runtime overlay")
    chest_preview = version in SPLIT_CORES
    if release_candidate:
        if not fixed_profile_fomod or not chest_preview or body_manifest.get("maleAnatomy") != "hidden":
            raise ValueError("Release requires fixed profile, split torso and hidden male anatomy")
        verify_record(esp, frozenset(SEXES))
    if chest_preview and inherit_tail_from is not None:
        raise ValueError("The 0.14 chest preview has no qualified inherited tail route")
    assets = {esp.name: (esp, sha256(esp))}
    if runtime is not None:
        if not release_candidate or runtime.name != Path(NATIVE).name:
            raise ValueError("Expected the fixed profile and CLAWDistribution.dll")
        assets[NATIVE] = (runtime, sha256(runtime))
    for relative, digest in sorted(files.items()):
        source = candidate / "resources" / relative
        if source.resolve(strict=True) != source:
            raise ValueError("Mismatched first-person resource " + relative)
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Mismatched first-person resource " + relative)
        if source.suffix == ".nif":
            require_static_nif(data, expected_sex=source.parent.name)
        assets[relative] = (source, digest)
    generated = {}
    tail_receipt = {}
    if fixed_profile_fomod:
        shared = {destination: f"shared/{destination}" for destination in assets}
        if chest_preview:
            for sex in SEXES:
                low = resource_paths(sex, 0)
                high = resource_paths(sex, 1)
                if assets[low][1] == assets[high][1]:
                    shared[low] = shared[high]
        members = {source: assets[destination] for destination, source in shared.items()}
        if chest_preview:
            alternatives = {sex: shared[resource_paths(sex, 1)] for sex in SEXES}
            if release_candidate:
                shared[NOTICE] = f"shared/{NOTICE}"
                instructions = "CLAW-VR-015.txt" if runtime is not None else "CLAW-VR.txt"
                text = (Path(__file__).resolve().parents[3] / "resources" / instructions).read_text(encoding="utf-8")
                if runtime is not None:
                    if version not in PREVIEWS:
                        raise ValueError("Unsupported static SE core")
                    text = text.replace("@VR_VERSION@", PREVIEWS[version]).replace("@SE_VERSION@", version)
                generated[shared[NOTICE]] = text.encode("utf-8")
            generated.update(fixed_profile_xml(shared, alternatives, chest_preview=not release_candidate,
                                               candidate=release_candidate, core_version=version))
        elif inherit_tail_from is None:
            alternatives = {sex: f"profiles/{sex}/{Path(LEGACY_ALIAS).name}" for sex in SEXES}
            members.update({source: assets[resource_paths(sex, 1)] for sex, source in alternatives.items()})
            generated = fixed_profile_xml(shared, alternatives)
        else:
            routes = certified_tail_xml(Path(inherit_tail_from))
            sys.path.insert(0, str(ROOT / "src/python/physics"))
            from fsmp_motion import bind_nif

            alternatives = {sex: shared[resource_paths(sex, 1)] for sex in SEXES}
            tail = {sex: f"profiles/{sex}/inherited-tail/{Path(LEGACY_ALIAS).name}" for sex in SEXES}
            for sex, member in tail.items():
                source, _ = assets[resource_paths(sex, 1)]
                generated[member], _ = bind_nif(source.read_bytes(), routes[sex])
            generated.update(fixed_profile_xml(shared, alternatives, tail))
            tail_receipt = {"inheritedTail": {"coreVersion": "0.11.0", "coreArchiveSha256": CORE_0110_SHA256,
                                             "coreInstallerChoice": "Faster HDT-SMP", "xmlPaths": routes,
                                             "default": "static", "runtimeQualified": False}}
    else:
        members = assets
    payload = {name: digest for name, (_, digest) in members.items()}
    payload.update({name: hashlib.sha256(raw).hexdigest() for name, raw in generated.items()})
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as writer:
        for relative, (source, _) in members.items():
            entry = zipfile.ZipInfo(relative)
            entry.compress_type = zipfile.ZIP_DEFLATED
            with source.open("rb") as content, writer.open(entry, "w") as target:
                shutil.copyfileobj(content, target)
        for relative, raw in generated.items():
            entry = zipfile.ZipInfo(relative)
            entry.compress_type = zipfile.ZIP_DEFLATED
            writer.writestr(entry, raw)
    with zipfile.ZipFile(archive) as opened:
        if len(opened.namelist()) != len(payload) or set(opened.namelist()) != set(payload) or any(
                hashlib.sha256(opened.read(name)).hexdigest() != digest for name, digest in payload.items()):
            raise ValueError("Assembled VR archive differs from its authored payload")
    if sha256(manifest) != manifest_sha:
        raise ValueError("First-person manifest changed during assembly")
    return {"archive": archive.name, "archiveSha256": sha256(archive),
            "resourceManifestSha256": manifest_sha, "payloadSha256": payload, **tail_receipt}


def replace_once(text, pattern, replacement, description):
    matches = list(re.finditer(pattern, text, flags=re.MULTILINE))
    if len(matches) != 1:
        raise ValueError(f"Expected one {description} in the authored CDD87 record")
    match = matches[0]
    return text[:match.start()] + replacement(match) + text[match.end():]


def armor_source(text, disabled, *, keep_stock_first_person=False):
    disabled = frozenset(disabled)
    if not disabled or not disabled.issubset(SEXES):
        raise ValueError("Explicit male and/or female model-range policy required")
    if not re.search(r"^FormKey: 0CDD87:Skyrim\.esm$", text, flags=re.MULTILINE):
        raise ValueError("Expected the base werewolf CDD87 armor addon")
    for sex in disabled:
        label = sex.capitalize()
        pattern = rf"(^WeightSliderEnabled:\n(?:(?:  Male|  Female): (?:True|False)\n)*?  {label}: )True$"
        text = replace_once(text, pattern, lambda match: match[1] + "False", f"{sex} weight slider")
    if keep_stock_first_person:
        return text
    pattern = r"^FirstPersonModel:\n(?: +[^\n]+\n)+"
    fields = "".join(f"  {sex.capitalize()}:\n    File: {armor_path(sex)}\n" for sex in SEXES)
    return replace_once(text, pattern, lambda _match: "FirstPersonModel:\n" + fields, "first-person models")


def addon_header(base_header):
    text = replace_once(base_header, r"^ModKey: CLAW\.esp$", lambda _match: f"ModKey: {ADDON}", "base mod key")
    text = replace_once(text, r"^  Flags:\n  - Small\n", lambda _match: "", "base small flag")
    return replace_once(
        text, r"^  MasterReferences:\n  - Master: Skyrim\.esm\n    FileSize: 0$",
        lambda match: match[0] + "\n  - Master: CLAW.esp\n    FileSize: 0", "base master list",
    )


def verify_record(esp, disabled, *, keep_stock_first_person=False):
    """Read back the file emitted by Spriggit before handing it to packaging."""
    from engine_audit import arma_summary
    from record_reader import FormKey, PluginFile

    with closing(PluginFile(esp)) as parsed:
        target = FormKey("Skyrim.esm", 0xCDD87)
        if parsed.masters != ["skyrim.esm", "claw.esp"] or set(parsed.records) != {target}:
            raise ValueError("VR add-on must contain only the declared CDD87 override")
        record = parsed.records[target]
        if record.signature != "ARMA":
            raise ValueError("Expected an armor add-on record")
        details = arma_summary(record)
        flags = [details["weightFlagBytes"][sex] for sex in SEXES]
        if flags != [0 if sex in disabled else 2 for sex in SEXES]:
            raise ValueError("Compiled model-range policy did not match the selected sexes")
        if details["race"] != FormKey("Skyrim.esm", 0xCDD84).text() or details["biped"]["mask"] != 4:
            raise ValueError("VR add-on must retain the werewolf race and body slot")
        expected_world = {
            sex: rf"Actors\WerewolfBeast\Character Assets\{sex.capitalize()}BodyWereWolf_1.NIF" for sex in SEXES
        }
        if details["worldModels"] != expected_world:
            raise ValueError("VR add-on must retain the same world models")
        paths = details["firstPersonRecordModels"]
        expected_first_person = (STOCK_FIRST_PERSON if keep_stock_first_person else
                                 {sex: armor_path(sex) for sex in SEXES})
        if paths != expected_first_person:
            raise ValueError("Compiled armor add-on first-person model paths differ from the selected mode")
        return {"formKey": target.text(), "modelRangeBytes": flags, "worldModels": expected_world,
                "firstPersonRecordModels": paths}


def build(output, disabled, *, compiler=None, resource_candidate=None, fixed_profile_fomod=False,
          keep_stock_first_person=False, inherit_tail_from=None):
    disabled = frozenset(disabled)
    if keep_stock_first_person and resource_candidate is not None:
        raise ValueError("--keep-stock-first-person requires a loose override without --resources")
    if fixed_profile_fomod and (disabled != frozenset(SEXES) or resource_candidate is None):
        raise ValueError("--fixed-profile-fomod requires both sexes range-disabled and --resources")
    if inherit_tail_from is not None and not fixed_profile_fomod:
        raise ValueError("--inherit-tail-from-claw-0110 requires --fixed-profile-fomod")
    from body_resource import safe_output, sha256
    from plugin import Spriggit, WRAPPER

    inputs = [BASE/"ArmorAddons"/ARMATURE, BASE/"RecordData.yaml", BASE/"spriggit-meta.json"]
    resource_inputs = [Path(resource_candidate) / "install-manifest.json"] if resource_candidate is not None else []
    if inherit_tail_from is not None:
        resource_inputs.append(Path(inherit_tail_from))
    output = safe_output(output, [*inputs, *resource_inputs])
    originals = [p.read_text(encoding="utf-8-sig") for p in inputs]
    source = armor_source(originals[0], disabled, keep_stock_first_person=keep_stock_first_person)
    header = addon_header(originals[1])
    meta = json.loads(originals[2])
    meta["ModKey"] = ADDON
    pins = {str(path):sha256(path) for path in inputs}
    output.mkdir(parents=True)
    generated = output/"sources"
    records = generated/"ArmorAddons"
    records.mkdir(parents=True)
    (records/ARMATURE).write_text(source,encoding="utf-8",newline="\n")
    (generated/"RecordData.yaml").write_text(header,encoding="utf-8",newline="\n")
    (generated/"spriggit-meta.json").write_text(json.dumps(meta,indent=2)+"\n",encoding="utf-8")

    package = output/"package"
    package.mkdir()
    esp = package/ADDON
    Spriggit(Path(compiler) if compiler else WRAPPER).build(generated, esp)
    result = verify_record(esp, disabled, keep_stock_first_person=keep_stock_first_person)
    if pins != {str(path):sha256(path) for path in inputs}:
        raise ValueError("Authored base record changed during the build")
    receipt = {"status":"VR_DISPATCH_CANDIDATE", "platform":"SkyrimVR",
               "baseInputSha256":pins, "addon":ADDON, "addonSha256":sha256(esp),
               "bytes":esp.stat().st_size, "runtimeQualified":False, **result}
    if resource_candidate is not None:
        archive_name = FIXED_PROFILE_NAME if fixed_profile_fomod else Path(ADDON).stem
        if inherit_tail_from is not None:
            archive_name = TAIL_REVIEW_NAME
        receipt.update(assemble(esp, resource_candidate, output / (archive_name + ".zip"),
                                fixed_profile_fomod=fixed_profile_fomod, inherit_tail_from=inherit_tail_from))
    if fixed_profile_fomod:
        receipt.update({"archiveMode": "fixed-profile-fomod", "legacyAlias": LEGACY_ALIAS})
    (output/"dispatch-build.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disable-range", choices=SEXES, action="append", required=True)
    parser.add_argument("--spriggit", type=Path)
    parser.add_argument("--resources", type=Path, help="Body candidate directory with install-manifest.json")
    parser.add_argument("--fixed-profile-fomod", action="store_true",
                        help="Private MO2 diagnostic with a fixed male or female legacy mesh selection")
    parser.add_argument("--inherit-tail-from-claw-0110", type=Path,
                        help="Exact CLAW 0.11.0 ZIP for an experimental inherited-tail FOMOD choice")
    parser.add_argument("--keep-stock-first-person", action="store_true",
                        help="Change only the world body weight-range flags and retain the base first-person paths")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.out, args.disable_range, compiler=args.spriggit, resource_candidate=args.resources,
                           fixed_profile_fomod=args.fixed_profile_fomod,
                           keep_stock_first_person=args.keep_stock_first_person,
                           inherit_tail_from=args.inherit_tail_from_claw_0110)))


if __name__ == "__main__":
    main()
