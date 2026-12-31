"""Compose a runtime-only FOMOD from explicit build outputs.

No historical candidate/source ZIP is an input. This command packages files; it
does not compile, install, publish or confer game acceptance on those files.

The external source directory must contain companion-manifest.json, schema1,
kind claw-native-source-companion. review records status source-closure-reviewed,
reviewId, nativeDllSha256 and the complete nativeSources relative-path/SHA map.
commonlib records repository, commit, sourceRoot and its license relative path.
files enumerates every other file as path, bytes, sha256 and role source/license.
The caller's review must establish closure completeness and actual build lineage;
this packager checks its bindings and exact inventory, without inferring them.
Source/SDK review is external provenance and is never included in the game ZIP.
Only runtime results, FOMOD, license notices and a short user README are shipped.
An optional source commit is checked against the actual local source inventory;
availability of that commit on the public service is a separate publication gate.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import struct
from types import ModuleType
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[3] / "claw"
sys.path.insert(0, str(ROOT / "src/python/build-tools"))
import matrix_parts

NAME = "CLAW - Customizable Lycanthrope Appearance and Weight"
ARCHIVE_NAME = "CLAW - Customizable Lycanthrope Appearance and Weight.zip"
VERSION = "0.12.0"
APPEARANCE_FILES = ("CoatLibrary.xml", "CoatMapping.xml", "CoatMatrix.xml")
APPEARANCE_PATH = "SKSE/Plugins/CLAW/"
RUNTIME_README = "resources/publication/runtime/README.md"
MODEL_SWAP_OVERRIDE = "RandomElegantWerewolves_MS.json"
MODEL_SWAP_SOURCE = "resources/compatibility/" + MODEL_SWAP_OVERRIDE
ANATOMY_VISIBILITY = "src/components/adult-anatomy/python/visual_variants.py"
NIF_RESOURCE = "src/python/vr/body_resource.py"
MESH = "Meshes/Actors/WerewolfBeast/Character Assets"
MOTION_PREFIX = "40 Motion/"
FSMP_PREFIX = MOTION_PREFIX + "FSMP/"
MOTION_XML = "SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWMotion"
FEMALE_MOTION_XML = MOTION_XML + "Female.xml"
MALE_MOTION_XML = MOTION_XML + "Male.xml"
BREAST_MOTION_PREFIXES = {
    'fsmp-breast': MOTION_PREFIX + 'FSMP Breast/',
    'fsmp-tail-breast': MOTION_PREFIX + 'FSMP Tail and Breast/',
}
ABDOMEN_PREFIX = MOTION_PREFIX + 'FSMP Abdomen/'
ABDOMEN_MOTION_PREFIXES = {
    'fsmp-abdomen': ABDOMEN_PREFIX,
    'fsmp-tail-abdomen': MOTION_PREFIX + 'FSMP Tail and Abdomen/',
}
ABDOMEN_XML = MOTION_XML.removesuffix('CLAWMotion') + 'CLAWAbdomenTrial.xml'
ABDOMEN_PARENT = 'NPC Spine [Spn0]'
ABDOMEN_DRIVER = 'CLAW Belly Motion'
ABDOMEN_CHAIN = (ABDOMEN_PARENT, (ABDOMEN_DRIVER,), 'frameInB')
ABDOMEN_BUILD_SOURCE = 'test/python/integration/abdomen_gravity_trial.py'
FSMP_HOOK = b'HDT Skinned Mesh Physics Object'
FSMP_RIG_SOURCE = Path("src/python/physics/fsmp_rig.py")
CBPC_FILES = {"SKSE/Plugins/" + prefix + suffix + ".txt"
              for prefix in ("CBPCMasterConfig_", "CBPConfig_") for suffix in ("CLAWMotion", "CLAWBreastMotion")}
FSMP_FILES = {MOTION_XML + sex + ".xml" for sex in ("Male", "Female")} | {
    MESH + "/" + sex + route + "_" + str(weight) + ".nif"
    for sex in ("male", "female") for route in ("bodywerewolf", "PlayerWerewolf") for weight in (0, 1)}
ARCHIVES = {".zip", ".7z", ".rar", ".tar", ".gz", ".gzip", ".tgz", ".bz2", ".bzip2",
            ".tbz", ".tbz2", ".xz", ".txz", ".lz", ".lzma", ".zst", ".zstd", ".tzst",
            ".cab", ".iso", ".arj", ".ace", ".bsa", ".ba2", ".jar", ".war", ".whl",
            ".nupkg", ".msix", ".appx", ".deb", ".rpm"}
COMPILED = {".dll", ".exe", ".pex", ".esp", ".esm", ".esl", ".pdb", ".lib",
            ".obj", ".o", ".a", ".so", ".dylib", ".pyc", ".wasm", ".exp", ".ilk",
            ".pch", ".idb", ".ipdb", ".iobj", ".res"} | ARCHIVES
SOURCE_PREFIXES = ("src/cpp/", "test/cpp/", "src/papyrus/claw/")
SOURCE_FILES = {"CMakeLists.txt", "resources/config/MorphLinks.xml", "src/python/build-tools/matrix_parts.py",
                "src/papyrus/claw/CLAWDistributionNative.psc",
                "src/python/build-tools/player_only_materials.py",
                "resources/publication/unified-installer/ModuleConfig.xml",
                "resources/publication/unified-installer/info.xml", RUNTIME_README, MODEL_SWAP_SOURCE,
                ANATOMY_VISIBILITY, NIF_RESOURCE}
HOST_SOURCES = {"src/papyrus/obody/CLAWOBodySourceHost.psc",
                "src/papyrus/obody/build.py", "src/papyrus/obody/README.md",
                "src/python/physics/wiring.py"}
MOTION_SOURCES = {"src/python/physics/" + name for name in
                  ("motion_adapter.py", "fsmp_motion.py", "build.py", "current_model.py", "recipe.json",
                   "capsules.json", "breast-motion.json", "motion-adapters.md")} | {FSMP_RIG_SOURCE.as_posix()}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def safe_name(name):
    path = PurePosixPath(name)
    if not name or path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name or str(path) != name:
        raise ValueError("Unsafe relative path: " + str(name))
    return name


def source_name(name):
    safe_name(name)
    parts = PurePosixPath(name).parts
    if any(part.lower() in {".git", "target", "local", "__pycache__"} for part in parts) or Path(name).suffix.lower() in COMPILED:
        raise ValueError("Compiled/archive/local material is not corresponding source: " + name)
    if Path(name).name in {"build.local.json", ".env"}:
        raise ValueError("Machine-local source input refused: " + name)
    return name


def validate_no_nested_archives(files):
    """Enforce a flat release container, including renamed archive payloads."""
    signatures = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08", b"7z\xbc\xaf\x27\x1c",
                  b"Rar!\x1a\x07", b"\x1f\x8b", b"BZh", b"\xfd7zXZ\x00", b"\x28\xb5\x2f\xfd",
                  b"MSCF", b"!<arch>\n", b"\xed\xab\xee\xdb")
    for name, data in files.items():
        safe_name(name)
        if (Path(name).suffix.lower() in ARCHIVES or data.startswith(signatures) or
                data[257:262] == b"ustar"):
            raise ValueError("Nested archive payload refused; provide unpacked source files: " + name)


def zip_bytes(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as writer:
        for name, data in sorted(files.items()):
            safe_name(name)
            item = zipfile.ZipInfo(name, (2026, 10, 31, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            writer.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return stream.getvalue()


def read_zip(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        if archive.testzip() or len(names) != len({name.casefold() for name in names}):
            raise ValueError("Damaged or case-colliding archive")
        return {safe_name(name): archive.read(name) for name in names}


class Inputs:
    def __init__(self):
        self.records = {}
        self.runtime_roles = {}

    def read(self, path):
        path = Path(path).absolute()
        if any(part.exists() and (part.is_symlink() or part.is_junction()) for part in (path, *path.parents)):
            raise ValueError("Linked input refused: " + str(path))
        path = path.resolve()
        if path not in self.records:
            if not path.is_file():
                raise ValueError("Missing required source/build input: " + str(path))
            data = path.read_bytes()
            if data.startswith(b"version https://git-lfs.github.com/spec/v1\n"):
                raise ValueError("Unmaterialized Git LFS source input: " + str(path))
            self.records[path] = data
        return self.records[path]

    def runtime(self, path, magic, role):
        original = Path(path)
        path = original.resolve()
        target = (ROOT / "target").resolve()
        if target not in path.parents or "references" in path.relative_to(target).parts:
            raise ValueError("Runtime input must be an explicit target build result, not a frozen reference: " + role)
        data = self.read(original)
        if len(data) < 24 or not data.startswith(magic):
            raise ValueError("Unexpected input header: " + role)
        self.runtime_roles[role] = {"path": path.relative_to(ROOT.resolve()).as_posix(),
                                    "sha256": sha(data), "bytes": len(data)}
        return data

    def verify(self):
        for path, data in self.records.items():
            if not path.is_file() or path.read_bytes() != data:
                raise ValueError("Input changed during packaging: " + str(path))


def tracked_source(inputs, include_host, include_motion=False, *, include_abdomen=False):
    tracked = subprocess.check_output(["git", "-C", str(ROOT.parent), "ls-files", "-z",
                                       "--", "claw", "common part/src", "common part/include", "tools/release-builder/src"])
    paths = set(tracked.decode("utf-8").split("\0"))
    names = sorted(p[5:] for p in paths if p.startswith("claw/"))
    builders = {"tools/release-builder/src/package-source-build.py", "tools/release-builder/src/build-unified-release.py"}
    common = {p for p in paths if p.startswith(("common part/src/", "common part/include/"))}
    shared = {"common part/" + name for name in ("include/Projection.h", "include/MatrixKernel.h",
              "src/CMakeLists.txt", "src/Projection.inl", "src/SourceBinding.inl", "src/MatrixKernel.cpp")}
    if not builders <= paths or not shared <= common:
        raise ValueError("Missing tracked packaging or shared kernel source")
    required = SOURCE_FILES | (HOST_SOURCES if include_host else set())
    required.update(appearance_source(name) for name in APPEARANCE_FILES)
    for index in (matrix_parts.MORPH, matrix_parts.COAT):
        _, parts = matrix_parts.resolve(inputs.read(ROOT / matrix_parts.CONFIG / index),
                                        lambda name: inputs.read(ROOT / matrix_parts.CONFIG / name))
        required.update(matrix_parts.CONFIG + "/" + name for name in parts)
    if include_motion: required.update(MOTION_SOURCES)
    if include_abdomen: required.add(ABDOMEN_BUILD_SOURCE)
    selected = {name for name in names if name.startswith(SOURCE_PREFIXES) or name in required}
    if not required.issubset(selected) or not any(name.startswith("src/cpp/") for name in selected):
        raise ValueError("Current source hierarchy/packager must be tracked (stage src/ before packaging)")
    files = {"claw/" + source_name(name): inputs.read(ROOT / name) for name in sorted(selected)}
    native = {name: sha(files["claw/" + name]) for name in selected
              if name == "CMakeLists.txt" or name.startswith(("src/cpp/", "test/cpp/"))}
    files.update({name: inputs.read(ROOT.parent / source_name(name)) for name in sorted(common | builders)})
    native.update({name: sha(files[name]) for name in common})
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True)
    dirty = subprocess.run(["git", "-C", str(ROOT.parent), "diff", "--quiet", "HEAD", "--"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    selection = {"scope": "Native DLL, matrix configuration and included Papyrus components; not full body authoring",
                 "gitHead": commit.stdout.strip() if commit.returncode == 0 else None,
                 "worktreeHasTrackedChanges": dirty.returncode != 0,
                 "workingFilePinsAreAuthoritative": True,
                 "selected": {name: {"sha256": sha(files["claw/" + name]), "bytes": len(files["claw/" + name])}
                              for name in sorted(selected)},
                 "omittedTrackedSource": {name: {"bytes": (ROOT / name).stat().st_size}
                     for name in names if name.startswith(("src/", "test/", "resources/")) and name not in selected and (ROOT / name).is_file()}}
    return files, native, commit.stdout.strip() if commit.returncode == 0 else None, selection


def companion(inputs, directory, native_sha, native_sources, commonlib_commit):
    manifest_data = inputs.read(Path(directory) / "companion-manifest.json")
    root = Path(directory).resolve()
    manifest = json.loads(manifest_data)
    if manifest.get("schemaVersion") != 1 or manifest.get("kind") != "claw-native-source-companion":
        raise ValueError("Expected a reviewed source-only companion directory manifest")
    review = manifest.get("review", {})
    commonlib = manifest.get("commonlib", {})
    if (review.get("status") != "source-closure-reviewed" or not review.get("reviewId") or
            review.get("nativeDllSha256") != native_sha or review.get("nativeSources") != native_sources):
        raise ValueError("Companion review does not bind this DLL and current native source bytes")
    if not re.fullmatch(r"[0-9a-f]{40}", commonlib_commit) or commonlib.get("commit") != commonlib_commit:
        raise ValueError("CommonLib source commit differs from the explicit build pin")
    if not isinstance(commonlib.get("repository"), str) or not commonlib["repository"].startswith("https://github.com/"):
        raise ValueError("CommonLib source repository must be explicitly recorded")
    source_root = safe_name(commonlib.get("sourceRoot", ""))
    files, licenses = {}, {}
    for row in manifest.get("files", []):
        name = source_name(row["path"])
        if name == "companion-manifest.json" or name.casefold() in {key.casefold() for key in files} or row.get("role") not in {"source", "license"}:
            raise ValueError("Duplicate companion path or unsupported role")
        data = inputs.read(root / name)
        if len(data) != row.get("bytes") or sha(data) != row.get("sha256"):
            raise ValueError("Companion source/license hash mismatch: " + name)
        files[name] = data
        if row["role"] == "license":
            licenses[name] = data
    inventory = set()
    for current, directories, names in os.walk(root, followlinks=False):
        for name in directories:
            path = Path(current) / name
            if path.is_symlink() or path.is_junction() or name == ".git":
                raise ValueError("Linked/Git companion directory refused")
        inventory.update((Path(current) / name).relative_to(root).as_posix() for name in names)
    if inventory != set(files) | {"companion-manifest.json"}:
        raise ValueError("Companion inventory differs from the reviewed complete file list")
    if not licenses or commonlib.get("license") not in licenses:
        raise ValueError("Reviewed CommonLib license and dependency notices are required")
    if not {source_root + "/CMakeLists.txt", source_root + "/include/SKSE/Version.h"}.issubset(files):
        raise ValueError("Missing declared CommonLib source/build inputs")
    public = {"schemaVersion": 1, "commonlib": commonlib, "review": review,
              "manifestSha256": sha(inputs.read(root / "companion-manifest.json")),
              "scope": "Caller-supplied source-closure review; packaging verifies bindings/inventory, not a new dependency build."}
    return files, licenses, public


MALE_FAMILIES = ("HIMBO", "Vanilla")
FEMALE_FAMILIES = ("CBBE", "3BA", "BHUNP", "UNP", "Vanilla")


def installer_help(config):
    """Refresh current installer descriptions without changing installation rules."""
    body_links = {
        "HIMBO": "HIMBO: https://www.nexusmods.com/skyrimspecialedition/mods/46311",
        "CBBE": "CBBE: https://www.nexusmods.com/skyrimspecialedition/mods/198",
        "3BA": ("CBBE: https://www.nexusmods.com/skyrimspecialedition/mods/198\n"
                "CBBE 3BA: https://www.nexusmods.com/skyrimspecialedition/mods/30174"),
        "BHUNP": "BHUNP: https://www.nexusmods.com/skyrimspecialedition/mods/31126",
        "UNP": "UNP Female Body Renewal: https://www.nexusmods.com/skyrimspecialedition/mods/1699",
    }
    for sex, families in (("male", MALE_FAMILIES), ("female", FEMALE_FAMILIES)):
        group = config.find("installSteps/installStep/optionalFileGroups/group[@name='" + sex.title() + " human body']")
        if group is None:
            raise ValueError("Missing current body installer group: " + sex)
        for family in families:
            description = group.find("plugins/plugin[@name='" + family + "']/description")
            if description is None:
                raise ValueError("Missing current body installer description: " + family)
            if family == "Vanilla":
                text = ("Body shape follows this sex's actual NPC weight; available head and stature traits are still inherited. "
                        "No replacement human body mod is required; this option uses the original Skyrim body.")
            elif family == "UNP":
                text = ("Classic UNP Female Body Renewal 4.6: body shape follows actual NPC weight; available head and stature traits are still inherited. "
                        "This archive supplies no runtime BodySlide morphs. Choose manually when its body meshes win; shared female-body paths and optional eyebrow plugins do not identify UNP. Human bodies and physics are not bundled.")
            else:
                text = ("Choose the body whose meshes actually win in your mod manager. Plugin markers only recommend a choice; "
                        "they cannot determine winning meshes, especially when several body mods are installed. Every family remains selectable. "
                        "Human bodies and physics are not bundled."
                        + (" Requires BHUNP 3.34 Advanced Ver4 built with body morphs." if family == "BHUNP" else ""))
            description.text = text + ("\n\n" + body_links[family] if family in body_links else "")
    host = config.find("installSteps/installStep/optionalFileGroups/group/plugins/plugin[@name='Use OBody presets for wild werewolves?']/description")
    if host is not None:
        host.text = ("Enable this optional adapter to let OBody NG assign ordinary human body presets to eligible werewolves first encountered in beast form. "
                     "CLAW uses those morph values to shape their wolf bodies. Existing assignments and OBody exclusions are respected.\n\n"
                     "If unchecked: CLAW makes no extra preset-assignment requests for these wild werewolves. "
                     "Normal human-to-wolf conversion, actor weight and morphs already supplied by OBody or another mod still work. "
                     "This does not disable OBody or clear existing assignments.\n\n"
                     "Requires OBody NG and its dependencies. This option is available only when OBody.esp is active.\n"
                     "OBody NG: https://www.nexusmods.com/skyrimspecialedition/mods/77016")


def profiles(data, family, male_family="HIMBO"):
    if family not in FEMALE_FAMILIES or male_family not in MALE_FAMILIES:
        raise ValueError("Select exactly one supported male and female body family")
    if b"<!" in data:
        raise ValueError("Declarations/entities are not supported in profile XML")
    tree = ET.fromstring(data)
    rows = tree.findall("Profile")
    inventory = {(row.get("sex"), row.get("family")) for row in rows}
    if (tree.tag != "MorphLinkProfiles" or len(rows) != 7 or inventory !=
            {("male", "HIMBO"), ("female", "CBBE"), ("female", "3BA"),
             ("female", "BHUNP"), ("female", "UNP"),
             ("male", "Vanilla"), ("female", "Vanilla")}):
        raise ValueError("Expected the canonical seven sex-specific body-family matrices")
    if any(not row.get('id') for row in rows) or len({row.get('id') for row in rows}) != 7:
        raise ValueError("Canonical matrices require seven distinct explicit profile identifiers")
    for old in tree.findall("Defaults"):
        tree.remove(old)
    selected = {("male", male_family), ("female", family)}
    male = next(row.get("id") for row in rows if (row.get("sex"), row.get("family")) == ("male", male_family))
    female = next(row.get("id") for row in rows if (row.get("sex"), row.get("family")) == ("female", family))
    if not male or not female or male == female:
        raise ValueError("Selected matrices must have distinct explicit profile identifiers")
    for row in rows:
        if (row.get("sex"), row.get("family")) not in selected:
            tree.remove(row)
    tree.insert(0, ET.Element("Defaults", male=male, female=female))
    ET.indent(tree)
    return ET.tostring(tree, encoding="utf-8") + b"\n"


def _material_adapter():
    spec = importlib.util.spec_from_file_location("claw_player_only_materials",
        ROOT / "src/python/build-tools/player_only_materials.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _hide_optional_anatomy(inputs, entries):
    path = ROOT / ANATOMY_VISIBILITY
    inputs.read(ROOT / NIF_RESOURCE)
    visibility = ModuleType('claw_core_anatomy_visibility')
    visibility.__file__ = str(path)
    exec(compile(inputs.read(path), str(path), 'exec'), visibility.__dict__)
    edits = {}
    for prefix in ('00 Base/', FSMP_PREFIX, ABDOMEN_PREFIX):
        for weight in (0, 1):
            member = f'{prefix}{MESH}/malebodywerewolf_{weight}.nif'
            if member in entries:
                original = entries[member]
                entries[member], edit = visibility.hide_core_anatomy(original)
                if edit is not None:
                    edits[member] = {'sourceSha256': sha(original), 'sha256': sha(entries[member]), 'edit': edit}
    return edits


def _nif_string_records(materials, payload):
    _, middle, types, indices, blocks, _ = materials.container(payload)
    reader = materials.Reader(middle)
    count, _ = reader.unpack('<II')
    strings = [reader.string() for _ in range(count)]
    records = {}
    for index, (kind_index, block) in enumerate(zip(indices, blocks, strict=True)):
        if types[kind_index] == 'NiStringExtraData':
            if len(block) != 8: raise ValueError('Unsupported motion string extra')
            key, value = struct.unpack('<II', block)
            if max(key, value) >= len(strings): raise ValueError('Invalid motion string extra index')
            records[index] = (strings[key], strings[value])
    return types, indices, blocks, strings, records


def _nif_fields(materials, payload):
    types, indices, blocks, strings, records = _nif_string_records(materials, payload)
    if types[indices[0]] != 'NiNode':
        raise ValueError('Unsupported motion Scene Root')
    root = blocks[0]
    if len(root) < 8:
        raise ValueError('Truncated motion Scene Root')
    count = struct.unpack_from('<I', root, 4)[0]
    if 8 + 4 * count > len(root):
        raise ValueError('Truncated motion root extras')
    refs = struct.unpack_from('<' + str(count) + 'I', root, 8)
    extras = {}
    if any(index >= len(blocks) for index in refs): raise ValueError('Invalid motion root reference')
    for index in refs:
        if index in records:
            key, value = records[index]
            if key in extras: raise ValueError('Ambiguous motion root string extra')
            extras[key] = value
    return types, indices, blocks, strings, refs, extras, records.values()


def _check_motion_nif(materials, core, hooked, sex):
    before, after = _nif_fields(materials, core), _nif_fields(materials, hooked)
    bt, bi, bb, bs, br, be, records = before
    at, ai, ab, ass, ar, ae, _ = after
    hook = FSMP_HOOK
    xml = (MOTION_XML + sex.title() + '.xml').encode('ascii')
    # BODYTRI may belong to individual geometries, not the Scene Root.
    tris = {_normalized_tri(value) for key, value in records if key == b'BODYTRI'}
    if tris != {'actors/werewolfbeast/character assets/' + sex + 'bodywerewolf.tri'} or any(
            key.strip().lower() == hook.lower() for key, _ in records):
        raise ValueError('Core motion input has mismatched BODYTRI or an existing FSMP hook')
    expected_types = bt if 'NiStringExtraData' in bt else bt + ['NiStringExtraData']
    if (at != expected_types or ai[:-1] != bi or len(ab) != len(bb) + 1 or ab[1:-1] != bb[1:] or
            ass[:len(bs)] != bs or any(value not in (hook, xml) for value in ass[len(bs):]) or
            ar != (*br, len(bb)) or ae != {**be, hook: xml} or
            ab[0][:4] != bb[0][:4] or ab[0][8 + 4 * len(ar):] != bb[0][8 + 4 * len(br):] or
            at[ai[-1]] != 'NiStringExtraData' or len(ab[-1]) != 8):
        raise ValueError('FSMP output changed core geometry/skin/material/strings or root hook scope')


def _fsmp_core_chains(inputs):
    rig_path = ROOT / FSMP_RIG_SOURCE
    rig = ModuleType('claw_fsmp_rig')
    exec(compile(inputs.read(rig_path), str(rig_path), 'exec'), rig.__dict__)
    recipes = rig_path.parent
    nodes = tuple(node for group in json.loads(inputs.read(recipes / 'recipe.json'))['groups']
                  for node in group['nodes'])
    breast_nodes = tuple(node for group in json.loads(inputs.read(recipes / 'breast-motion.json'))['groups']
                         for node in group['nodes'])
    return rig, {sex: rig.core_chains(nodes, breast_nodes if sex == 'Female' else ())
                 for sex in ('Male', 'Female')}


def _tail_chains(chains):
    return tuple(chain for chain in chains if chain[0] == 'Tails')


def _tail_only_fsmp_rig(payload, rig, chains, *, allow_without_breast=False):
    try:
        rig.validate_core(payload, chains)
    except ValueError:
        without_breast = tuple(chain for chain in chains if chain[2] != 'frameInA')
        if not allow_without_breast or without_breast == chains:
            raise
        rig.validate_core(payload, without_breast)
    tail = _tail_chains(chains)
    retained = {name for anchor, nodes, _ in tail for name in (anchor, *nodes)}
    root = ET.fromstring(payload)
    for item in list(root):
        if item.get('name', item.get('bodyB')) not in retained:
            root.remove(item)
    result = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    rig.validate_core(result, tail)
    return result


def _breast_rig_variants(payload, tail_payload, rig, female_chains):
    """Admit a breast-only rig or a combined rig with the exact selected tail."""
    tail = _tail_chains(female_chains)
    breast = tuple(chain for chain in female_chains if chain[2] == 'frameInA')
    breast_drivers = tuple(node for _, drivers, _ in breast for node in drivers)
    try:
        rig.validate_core(payload, breast, center_of_mass=breast_drivers)
    except ValueError:
        rig.validate_core(payload, tail + breast, center_of_mass=breast_drivers)
        combined = ET.fromstring(payload)
        retained = {name for anchor, drivers, _ in breast for name in (anchor, *drivers)}
        breast_root, provided_tail = ET.Element('system'), ET.Element('system')
        for item in combined:
            target = breast_root if item.get('name', item.get('bodyB')) in retained else provided_tail
            target.append(item)
        if rig.signature(provided_tail) != rig.signature(ET.fromstring(tail_payload)):
            raise ValueError('Combined breast rig must preserve the exact selected female tail')
    else:
        breast_root = ET.fromstring(payload)

    for driver in breast_drivers:
        gravity = float(breast_root.findtext(f"bone[@name='{driver}']/gravity-factor"))
        if not 0.0 < gravity <= 1.0:
            raise ValueError('Breast motion requires positive native gravity for ' + driver)

    combined = ET.fromstring(tail_payload)
    combined.extend(breast_root)
    results = {}
    for mode, root, chains in (('fsmp-breast', breast_root, breast),
                               ('fsmp-tail-breast', combined, tail + breast)):
        ET.indent(root)
        result = ET.tostring(root, encoding='utf-8', xml_declaration=True) + b'\n'
        rig.validate_core(result, chains, center_of_mass=breast_drivers)
        results[BREAST_MOTION_PREFIXES[mode] + FEMALE_MOTION_XML] = result
    return results


def _motion_sources(mode):
    if mode in ABDOMEN_MOTION_PREFIXES:
        return ({'male': ABDOMEN_PREFIX, 'female': ABDOMEN_PREFIX},
                {ABDOMEN_XML: ABDOMEN_MOTION_PREFIXES[mode] + ABDOMEN_XML})
    male = mode in ('fsmp', 'fsmp-tail-breast')
    female = mode != 'none'
    models = {'male': FSMP_PREFIX if male else '00 Base/',
              'female': FSMP_PREFIX if female else '00 Base/'}
    xml = {}
    if male:
        xml[MALE_MOTION_XML] = FSMP_PREFIX + MALE_MOTION_XML
    if female:
        xml[FEMALE_MOTION_XML] = BREAST_MOTION_PREFIXES.get(mode, FSMP_PREFIX) + FEMALE_MOTION_XML
    return models, xml


def _validate_fsmp_rigs(files, inputs, prefix='', *, tail_only=False):
    rig, chains_by_sex = _fsmp_core_chains(inputs)
    for sex, chains in chains_by_sex.items():
        name = prefix + MOTION_XML + sex + '.xml'
        if name not in files:
            raise ValueError('Missing FSMP motion configuration: ' + name)
        try:
            rig.validate_core(files[name], _tail_chains(chains) if tail_only else chains)
        except ValueError as error:
            raise ValueError(f'{name}: {error}') from error


def _motion_payload(inputs, receipt_path, provider, core_inputs, core_bodies, materials, *,
                    allow_without_breast=False):
    """Consume an existing builder receipt; never generate physics or qualify it."""
    payload = inputs.read(receipt_path)
    if len(payload) > 16 * 1024 * 1024: raise ValueError('Motion receipt exceeds bounded size')
    report = json.loads(payload)
    status = 'built-offline-motion-adapter-runtime-pending' if provider == 'cbpc' else 'built-offline-FSMP-motion-runtime-pending'
    if (report.get('schemaVersion') != 1 or report.get('provider') != provider or report.get('status') != status or
            report.get('collisionResponseEnabled') is not False):
        raise ValueError('Expected original motion-only builder receipt for ' + provider)
    resources = report.get('resources', {})
    if set(resources) != {'male0', 'male1', 'female0', 'female1', 'skeleton'}:
        raise ValueError('Motion receipt requires four endpoints and skeleton')
    for role, row in resources.items():
        actual = inputs.read(row['path'])
        if type(row.get('bytes')) is not int or row['bytes'] != len(actual) or row.get('sha256') != sha(actual):
            raise ValueError('Changed motion resource: ' + role)
        if role != 'skeleton' and actual != core_inputs[role]:
            raise ValueError('Motion resource does not match selected core endpoint: ' + role)
    sources = report.get('sourceInputs')
    if not isinstance(sources, list) or not sources: raise ValueError('Motion builder source pins required')
    for row in sources:
        actual = inputs.read(row['path'])
        if row.get('bytes') != len(actual) or row.get('sha256') != sha(actual):
            raise ValueError('Changed motion builder source')
    expected = (CBPC_FILES if provider == 'cbpc' else FSMP_FILES) | {'README.txt'}
    rows = report.get('files', [])
    names = [safe_name(row['path']) for row in rows]
    if len(names) != len(set(names)) or set(names) != expected:
        raise ValueError('Unexpected or incomplete motion payload')
    folder = Path(receipt_path).parent / 'package'
    if {p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()} != expected:
        raise ValueError('Unlisted motion payload file')
    files = {}
    for row in rows:
        data = inputs.read(folder / row['path'])
        if row.get('bytes') != len(data) or row.get('sha256') != sha(data):
            raise ValueError('Changed motion payload: ' + row['path'])
        if row['path'] != 'README.txt': files[row['path']] = data
    if provider == 'fsmp':
        for role, core in core_bodies.items():
            sex, weight = role[:-1], role[-1]
            paths = [MESH + '/' + sex + route + '_' + weight + '.nif' for route in ('bodywerewolf', 'PlayerWerewolf')]
            if files[paths[0]] != files[paths[1]]: raise ValueError('FSMP armor routes differ')
            _check_motion_nif(materials, core, files[paths[0]], sex)
        rig_path = ROOT / FSMP_RIG_SOURCE
        rig_bytes = inputs.read(rig_path)
        if not any(Path(row['path']).parts[-len(FSMP_RIG_SOURCE.parts):] == FSMP_RIG_SOURCE.parts
                   and inputs.read(row['path']) == rig_bytes for row in sources):
            raise ValueError('FSMP motion system requires identical builder and package rig source')
        rig, chains_by_sex = _fsmp_core_chains(inputs)
        for sex, chains in chains_by_sex.items():
            name = MOTION_XML + sex + '.xml'
            try:
                files[name] = _tail_only_fsmp_rig(files[name], rig, chains,
                                                  allow_without_breast=allow_without_breast)
            except ValueError as error:
                raise ValueError(f'{name}: {error}') from error
    return files, {'provider': provider, 'receiptSha256': sha(payload), 'resources': resources,
                   'runtimeQualified': False, 'sharedTriSha256': {sex: sha(core_inputs[sex + 'Tri']) for sex in ('male', 'female')}}


def _abdomen_model_contract(materials, source, candidate, sex):
    """Verify the named model routing and skin ownership after reading ZIP bytes."""
    before, after = (_nif_fields(materials, model) for model in (source, candidate))
    hook = (FSMP_HOOK, ABDOMEN_XML.encode('ascii'))
    for fields, expected_hooks in ((before, []), (after, [hook])):
        records = list(fields[-1])
        hooks = [(key, value) for key, value in records if key.strip().lower() == FSMP_HOOK.lower()]
        tris = {_normalized_tri(value) for key, value in records if key == b'BODYTRI'}
        if (hooks != expected_hooks or any(fields[-2].get(key) != value for key, value in expected_hooks) or
                tris != {'actors/werewolfbeast/character assets/' + sex + 'bodywerewolf.tri'}):
            raise ValueError('Abdomen model requires its own root FSMP hook and matching BODYTRI')

    def catalog(fields):
        types, indices, blocks, strings, *_ = fields
        kinds = [types[i] for i in indices]
        named = {}
        for index, (kind, block) in enumerate(zip(kinds, blocks, strict=True)):
            if kind not in ('NiNode', 'BSTriShape', 'BSSubIndexTriShape'):
                continue
            name, = struct.unpack_from('<I', block)
            named[index] = (kind, strings[name])
        return named, Counter(block for kind, block in zip(kinds, blocks, strict=True) if kind == 'BSShaderTextureSet')

    original, textures = catalog(before)
    updated, new_textures = catalog(after)
    expected = Counter(original.values())
    driver_key = ('NiNode', ABDOMEN_DRIVER.encode('ascii'))
    expected[driver_key] += 1
    if Counter(updated.values()) != expected or new_textures != textures:
        raise ValueError('Abdomen model must retain its source shapes, skeleton and materials')
    driver, = [index for index, name in updated.items() if name == driver_key]
    parent, = [index for index, name in updated.items() if name == ('NiNode', ABDOMEN_PARENT.encode('ascii'))]
    types, indices, blocks, *_ = after
    parent_block = blocks[parent]
    extra_count, = struct.unpack_from('<I', parent_block, 4)
    child_offset = 72 + 4 * extra_count
    child_count, = struct.unpack_from('<I', parent_block, child_offset)
    if not 0 < child_count <= len(blocks):
        raise ValueError('Missing or invalid abdomen driver parent')
    children = struct.unpack_from(f'<{child_count}I', parent_block, child_offset + 4)
    if children.count(driver) != 1:
        raise ValueError('Missing or invalid abdomen driver parent')
    weighted_shapes = set()
    for index, (kind, name) in updated.items():
        if kind not in ('BSTriShape', 'BSSubIndexTriShape'):
            continue
        block = blocks[index]
        extras, = struct.unpack_from('<I', block, 4)
        skin, = struct.unpack_from('<I', block, 88 + 4 * extras)
        if skin == 0xffffffff:
            continue
        if skin >= len(blocks) or types[indices[skin]] not in ('NiSkinInstance', 'BSDismemberSkinInstance'):
            raise ValueError('Invalid abdomen model skin instance')
        skin_block = blocks[skin]
        count, = struct.unpack_from('<I', skin_block, 12)
        if count > len(blocks):
            raise ValueError('Invalid abdomen model skin bone count')
        bones = struct.unpack_from(f'<{count}I', skin_block, 16)
        if driver in bones:
            weighted_shapes.add(name)
    if weighted_shapes != {b'body', b'fur_belly'}:
        raise ValueError('Abdomen driver must be limited to body and belly fur')


def _normalized_tri(value):
    return value.decode('ascii').replace('\\', '/').casefold().removeprefix('meshes/')


def _abdomen_rig_variants(inputs, abdomen, tails):
    rig, chains = _fsmp_core_chains(inputs)
    rig.validate_core(abdomen, (ABDOMEN_CHAIN,))
    root = ET.fromstring(abdomen)
    if not 0 < float(root.findtext(f"bone[@name='{ABDOMEN_DRIVER}']/gravity-factor")) <= 1:
        raise ValueError('Abdomen motion requires positive native gravity')
    male, female = (ET.fromstring(tails[name]) for name in (MALE_MOTION_XML, FEMALE_MOTION_XML))
    if rig.signature(male) != rig.signature(female):
        raise ValueError('One shared abdomen hook requires the same tail graph for both sexes')
    root.extend(male)
    ET.indent(root)
    combined = ET.tostring(root, encoding='utf-8', xml_declaration=True) + b'\n'
    rig.validate_core(combined, (ABDOMEN_CHAIN, *_tail_chains(chains['Male'])))
    return {ABDOMEN_MOTION_PREFIXES['fsmp-abdomen'] + ABDOMEN_XML: abdomen,
            ABDOMEN_MOTION_PREFIXES['fsmp-tail-abdomen'] + ABDOMEN_XML: combined}


def _abdomen_payload(inputs, receipt_path, core_inputs, core_bodies, materials, tails):
    payload = inputs.read(receipt_path)
    if len(payload) > 16 * 1024 * 1024:
        raise ValueError('Abdomen receipt exceeds bounded size')
    report = json.loads(payload)
    if report.get('schema') != 'claw-abdomen-gravity-trial/1':
        raise ValueError('Expected the original abdomen build receipt')
    folder = Path(receipt_path).parent
    rig = report['overlays']['gravity']
    if rig['destination'] != ABDOMEN_XML:
        raise ValueError('Abdomen gravity XML destination differs from its hook')
    abdomen = inputs.read(folder / 'gravity' / ABDOMEN_XML)
    if rig['sha256'] != sha(abdomen):
        raise ValueError('Abdomen gravity XML hash differs from its receipt')
    files = _abdomen_rig_variants(inputs, abdomen, tails)
    if set(report['endpoints']) != {role[:-1] + 'bodywerewolf_' + role[-1] + '.nif' for role in core_bodies}:
        raise ValueError('Abdomen build must cover every sex and weight endpoint')
    for role, core in core_bodies.items():
        sex, weight = role[:-1], role[-1]
        name = f'{sex}bodywerewolf_{weight}.nif'
        row = report['endpoints'][name]
        raw = inputs.read(folder / 'shared' / MESH / name)
        if (row['sourceSha256'] != sha(core_inputs[role]) or row['nifSha256'] != sha(raw) or
                row['triSha256'] != sha(core_inputs[sex + 'Tri'])):
            raise ValueError('Abdomen model/paired TRI does not match its source receipt: ' + name)
        if inputs.read(folder / 'shared' / MESH / (sex + 'bodywerewolf.tri')) != core_inputs[sex + 'Tri']:
            raise ValueError('Abdomen build TRI differs from its matching core TRI: ' + name)
        data, _ = materials.adapt_nif(raw)
        try:
            _abdomen_model_contract(materials, core, data, sex)
        except (IndexError, struct.error) as error:
            raise ValueError('Malformed abdomen model ' + name) from error
        zero = ABDOMEN_PREFIX + MESH + f'/{sex}bodywerewolf_0.nif'
        if weight == '1' and core == core_bodies[sex + '0'] and data == files[zero]:
            continue
        files[ABDOMEN_PREFIX + MESH + '/' + name] = data
    return files, {'receiptSha256': sha(payload), 'runtimeQualified': False,
                   'driver': ABDOMEN_DRIVER, 'sourceEndpoints': report['endpoints']}


def appearance_source(name):
    folder = matrix_parts.CONFIG if name == matrix_parts.COAT else "resources/appearance"
    return folder + "/" + name


def matrix_members(entries, folder, index):
    prefix = folder + "/" + APPEARANCE_PATH
    try:
        _, parts = matrix_parts.resolve(entries[prefix + index], lambda name: entries[prefix + name])
    except KeyError as error:
        raise ValueError(f"Missing matrix input {error}") from error
    return {APPEARANCE_PATH + name for name in parts}


def installer(template, entries, motion=False, breast_motion=False, *, abdomen_motion=False):
    config = ET.fromstring(template)
    config.find("moduleName").text = NAME
    required = config.find("requiredInstallFiles")
    required.clear()
    destinations = {"CLAW.esp", MODEL_SWAP_OVERRIDE} | {MESH + "/" + sex + "bodywerewolf" + ending
        for sex in ("male", "female") for ending in ("_0.nif", "_1.nif", ".tri")}
    destinations.update(MESH + "/" + sex + "PlayerWerewolf" + ending
        for sex in ("male", "female") for ending in ("_0.nif", "_1.nif"))
    destinations.update(APPEARANCE_PATH + name for name in APPEARANCE_FILES)
    destinations.update(matrix_members(entries, "00 Base", matrix_parts.COAT))
    for destination in sorted(destinations):
        source = "00 Base/" + destination.replace("PlayerWerewolf", "bodywerewolf")
        if source not in entries:
            source = source.replace("bodywerewolf_1.nif", "bodywerewolf_0.nif")
        ET.SubElement(required, "file", source=source, destination=destination)
    old = config.find("moduleDependencies")
    if old is not None:
        config.remove(old)
    dependencies = ET.Element("moduleDependencies", operator="And")
    ET.SubElement(dependencies, "fileDependency", file="RaceMenu.esp", state="Active")
    config.insert(1, dependencies)
    steps = config.find("installSteps")
    steps[0].set("name", "Required bodies and human morph linkage")
    option = steps[0].find("optionalFileGroups/group/plugins/plugin")
    option.set("name", "Required human morph linkage")
    option.find("description").text = "Carries human body morphs and declared NPC weight inputs into werewolf form. Requires matching SKSE, RaceMenu and Address Library. Select the actual male and female bodies on the following pages. Install Elegant Werewolf Player Only FOMOD separately for the base skin: https://www.nexusmods.com/skyrimspecialedition/mods/93336. Optional Randomized coat installation is described in the archive README."
    descriptor = option.find("typeDescriptor")
    descriptor.clear()
    ET.SubElement(descriptor, "type", name="Required")
    family_step = steps[1]
    family_step.set("name", "Male body")
    visible = family_step.find("visible")
    if visible is not None:
        family_step.remove(visible)
    groups = family_step.find("optionalFileGroups")
    groups.clear(); groups.set("order", "Explicit")
    def marker_pattern(parent, markers, kind):
        pattern = ET.SubElement(parent, "pattern")
        required = ET.SubElement(pattern, "dependencies", operator="And")
        for marker in markers:
            ET.SubElement(required, "fileDependency", file=marker, state="Active")
        ET.SubElement(pattern, "type", name=kind)
    def no_active_markers_pattern(parent, markers):
        pattern = ET.SubElement(parent, "pattern")
        dependencies = ET.SubElement(pattern, "dependencies", operator="And")
        for marker in markers:
            absent = ET.SubElement(dependencies, "dependencies", operator="Or")
            for state in ("Missing", "Inactive"):
                ET.SubElement(absent, "fileDependency", file=marker, state=state)
        ET.SubElement(pattern, "type", name="Recommended")
    for sex, families in (("male", MALE_FAMILIES), ("female", FEMALE_FAMILIES)):
        group = ET.SubElement(groups, "group", name=sex.title()+" human body", type="SelectExactlyOne")
        options = ET.SubElement(group, "plugins", order="Explicit")
        for family in families:
            choice = ET.SubElement(options, "plugin", name=family)
            ET.SubElement(choice, "description")
            ET.SubElement(ET.SubElement(choice, "conditionFlags"), "flag", name=sex+"Family").text = family
            if family == "UNP":
                # Renewal has no unique installed body marker. Never infer it
                # from common femalebody paths or its optional eyebrow plugin.
                ET.SubElement(ET.SubElement(choice, "typeDescriptor"), "type", name="Optional")
                continue
            dependent = ET.SubElement(ET.SubElement(choice, "typeDescriptor"), "dependencyType")
            ET.SubElement(dependent, "defaultType", name="Optional")
            patterns = ET.SubElement(dependent, "patterns")
            if family == "HIMBO": marker_pattern(patterns, ("HIMBO.esp",), "Recommended")
            elif family == "CBBE":
                marker_pattern(patterns, ("BHUNP3BBB.esp",), "Optional")
                marker_pattern(patterns, ("3BBB.esp",), "Optional")
                marker_pattern(patterns, ("CBBE.esp",), "Recommended")
            elif family == "3BA":
                marker_pattern(patterns, ("BHUNP3BBB.esp",), "Optional")
                marker_pattern(patterns, ("3BBB.esp",), "Recommended")
            elif family == "BHUNP": marker_pattern(patterns, ("BHUNP3BBB.esp",), "Recommended")
            else:
                no_active_markers_pattern(patterns, ("HIMBO.esp",) if sex == "male" else
                                          ("BHUNP3BBB.esp", "3BBB.esp", "CBBE.esp"))
    female_group = groups[1]
    groups.remove(female_group)
    female_step = ET.Element("installStep", name="Female body")
    ET.SubElement(female_step, "optionalFileGroups", order="Explicit").append(female_group)
    steps.insert(list(steps).index(family_step)+1, female_step)
    old = config.find("conditionalFileInstalls")
    if old is not None: config.remove(old)
    patterns = ET.SubElement(ET.SubElement(config, "conditionalFileInstalls"), "patterns")
    for male in MALE_FAMILIES:
        for female in FEMALE_FAMILIES:
            pattern = ET.SubElement(patterns, "pattern")
            dependencies = ET.SubElement(pattern, "dependencies", operator="And")
            ET.SubElement(dependencies, "flagDependency", flag="maleFamily", value=male)
            ET.SubElement(dependencies, "flagDependency", flag="femaleFamily", value=female)
            ET.SubElement(ET.SubElement(pattern, "files"), "folder",
                          source="20 Human Family/"+male+"-and-"+female, destination="", priority="0")
    if motion:
        bodies = [node for node in required if node.get('destination', '').endswith('.nif')]
        for node in bodies: required.remove(node)
        step = ET.SubElement(steps, 'installStep', name='Werewolf motion')
        motion_groups = ET.SubElement(step, 'optionalFileGroups', order='Explicit')
        provider = 'Requires a runtime-matched Faster HDT-SMP installation: https://www.nexusmods.com/skyrimspecialedition/mods/57339.'
        independent = breast_motion or abdomen_motion
        extra_effect, extra_flags = ('abdomen', ABDOMEN_MOTION_PREFIXES) if abdomen_motion else ('breast', BREAST_MOTION_PREFIXES)
        settings = (
            ('tailMotion', 'Tail motion', ('Disable tail motion', 'Enable tail motion'),
             ('off', 'on'), 'Adds tail motion to both sexes.'),
            (extra_effect + 'Motion', extra_effect.title() + ' motion',
             ('Disable ' + extra_effect + ' motion', 'Enable ' + extra_effect + ' motion'), ('off', 'on'),
             'Adds experimental abdomen motion to both sexes.' if abdomen_motion else
             'Experimental female werewolf motion. Use a provider build qualified for breast bone writeback.'),
        ) if independent else (
            ('physicsMode', 'One werewolf motion provider', ('None', 'Faster HDT-SMP'), ('none', 'fsmp'),
             'Adds tail motion to both sexes.'),
        )
        for flag, group_name, names, values, description in settings:
            group = ET.SubElement(motion_groups, 'group', name=group_name, type='SelectExactlyOne')
            options = ET.SubElement(group, 'plugins', order='Explicit')
            for enabled, (value, name) in enumerate(zip(values, names, strict=True)):
                option = ET.SubElement(options, 'plugin', name=name)
                requirement = provider
                if flag == 'abdomenMotion':
                    requirement = ('Requires a runtime-matched Faster HDT-SMP build with parent-relative '
                                   'writeback for the CLAW abdomen driver.')
                ET.SubElement(option, 'description').text = description + ' ' + requirement if enabled else (
                    'Leave this motion effect disabled.' if independent else 'No CLAW werewolf motion configuration.')
                ET.SubElement(ET.SubElement(option, 'conditionFlags'), 'flag', name=flag).text = value
                ET.SubElement(ET.SubElement(option, 'typeDescriptor'), 'type',
                              name='Optional' if enabled else 'Recommended')
        modes = ('none', 'fsmp', *extra_flags) if independent else ('none', 'fsmp')
        for mode in modes:
            pattern = ET.SubElement(patterns, 'pattern')
            dependencies = ET.SubElement(pattern, 'dependencies', operator='And')
            if independent:
                ET.SubElement(dependencies, 'flagDependency', flag='tailMotion',
                              value='on' if mode in ('fsmp', 'fsmp-tail-' + extra_effect) else 'off')
                ET.SubElement(dependencies, 'flagDependency', flag=extra_effect + 'Motion',
                              value='on' if mode in extra_flags else 'off')
            else:
                ET.SubElement(dependencies, 'flagDependency', flag='physicsMode', value=mode)
            files = ET.SubElement(pattern, 'files')
            models, xml = _motion_sources(mode)
            for body in bodies:
                source, destination = body.get('source'), body.get('destination')
                sex = 'female' if PurePosixPath(destination).name.startswith('female') else 'male'
                source = models[sex] + source.removeprefix('00 Base/')
                ET.SubElement(files, 'file', source=source, destination=destination)
            for destination, source in sorted(xml.items()):
                ET.SubElement(files, 'file', source=source, destination=destination)
    if not any(name.startswith("30 OBody Source/") for name in entries):
        for step in list(steps):
            if any(row.get("source") == "30 OBody Source" for row in step.findall(".//files/folder")):
                steps.remove(step)
    installer_help(config)
    if motion:
        for description in config.findall('.//description'):
            if description.text:
                description.text = description.text.replace('Human bodies and physics are not bundled.',
                    'Human bodies are not bundled. Select werewolf motion separately.')
    ET.indent(config)
    # Vortex re-encodes this string as UTF-16 but strips only double-quoted
    # encoding declarations. Omit ElementTree's single-quoted declaration.
    return ET.tostring(config, encoding="utf-8", xml_declaration=False)


def audit_external_coats(entries):
    """Permit only references to the ten sets in the official optional download."""
    prefix = "00 Base/" + APPEARANCE_PATH
    catalog = ET.fromstring(entries[prefix + "CoatLibrary.xml"])
    if (catalog.tag != "CoatLibrary" or catalog.get("schemaVersion") != "2" or
            catalog.get("id") != "randomized" or
            catalog.get("sourceArchiveSha256") != "0cec26f8b14a1a91aa8ffc0e14ca80989deda1f5a7d2386d11451af5cf52b0a8"):
        raise ValueError("Expected the official Elegant Randomized external catalog")

    patterns = catalog.findall("Patterns/Pattern")
    expected_ids = {"black", "brown", "grey", "timber", "timber-dark", "valley-black",
                    "valley-brown", "valley-grey", "valley-white", "white"}
    if len(patterns) != len(expected_ids) or {row.get("id") for row in patterns} != expected_ids:
        raise ValueError("Incomplete external coat catalog")
    maps = {"body.dds", "head.dds", "furarms.dds", "furback.dds", "furbelly.dds",
            "furchest.dds", "furface.dds", "furshoulders.dds", "furtail.dds"}
    for pattern in patterns:
        folder = pattern.get("id").replace("-", "")
        if len(pattern) != len(maps) or {row.get("name") for row in pattern} != maps:
            raise ValueError("Incomplete external coat texture set")
        for row in pattern:
            path = "textures/diverseelegantwerewolves/" + folder + "/" + row.get("name")
            if (row.tag != "Texture" or row.get("path", "").lower() != path or
                    not re.fullmatch(r"[0-9a-f]{64}", row.get("sha256", "")) or
                    not row.get("bytes", "").isascii() or not row.get("bytes", "").isdecimal() or
                    not 128 <= int(row.get("bytes")) <= 64 * 1024 * 1024):
                raise ValueError("Invalid external coat texture reference")

    mapping = ET.fromstring(entries[prefix + "CoatMapping.xml"])
    materials = {"randomized/" + name for name in expected_ids}
    policy_tags = {"Group", "SkinGroup", "HairGroup", "PairRestriction"}
    records = [row for row in mapping if row.tag not in policy_tags]
    if ({row.get("material") for row in mapping.findall("Range")} != materials or
            any(row.tag not in {"Range", "Manual", "Alias"} or row.get("material") not in materials for row in records)):
        raise ValueError("Coat mapping and external catalog do not agree")
    groups = mapping.findall("Group")
    skin_groups, hair_groups = mapping.findall("SkinGroup"), mapping.findall("HairGroup")
    restrictions = mapping.findall("PairRestriction")
    if mapping.get("schemaVersion") == "2":
        choices = {row.get("id") for row in records if row.tag != "Alias"}
        variants = [row.get("id") for group in groups for row in group.findall("Variant")]
        if (not groups or len(variants) != len(set(variants)) or set(variants) != choices or
                any(not group.findall("Anchor") or not group.findall("Variant") for group in groups)):
            raise ValueError("Coat colour groups and logical choices do not agree")
        if bool(skin_groups) != bool(hair_groups):
            raise ValueError("Regional coats require skin and hair palettes")
        seed = mapping.get("regionalSeed")
        if seed is not None and (seed != "reference" or not skin_groups):
            raise ValueError("Invalid regional seed mode")
        by_id = {row.get("id"): row.get("material") for row in records if row.tag != "Alias"}
        for palette in (skin_groups, hair_groups):
            regional = [row.get("id") for group in palette for row in group.findall("Variant")]
            if ((seed is None and len(regional) != len(set(regional))) or not set(regional) <= choices or
                    any(not group.findall("Anchor") or not group.findall("Variant") for group in palette)):
                raise ValueError("Invalid regional coat groups")
            if seed:
                for group in palette:
                    names = [by_id[row.get("id")] for row in group.findall("Variant")]
                    if len(names) != len(set(names)):
                        raise ValueError("Duplicate regional coat material")
        for group in groups + skin_groups + hair_groups:
            for anchor in group.findall("Anchor"):
                if (set(anchor.attrib) != {"red", "green", "blue"} or
                        any(not math.isfinite(float(value)) or not 0 <= float(value) <= 1 for value in anchor.attrib.values())):
                    raise ValueError("Invalid coat colour anchor")
        if restrictions:
            if len(restrictions) != 1 or not skin_groups:
                raise ValueError("Invalid coat pair restriction")
            restriction = restrictions[0]
            expected = {"skinGroups", "hairGroups", "bodyFallback", "hairFallback"}
            if set(restriction.attrib) != expected or not len(restriction):
                raise ValueError("Invalid coat pair restriction")
            for name, palette in (("skinGroups", skin_groups), ("hairGroups", hair_groups)):
                ids = restriction.attrib[name].split()
                if not ids or len(ids) != len(set(ids)) or not set(ids) <= {group.get("id") for group in palette}:
                    raise ValueError("Unknown or duplicate coat pair group")
            restricted = []
            for row in restriction:
                if row.tag != "Pattern" or len(row) or set(row.attrib) != {"id"} or row.get("id") not in choices:
                    raise ValueError("Invalid restricted coat pattern")
                restricted.append(by_id[row.get("id")])
            fallbacks = {by_id.get(restriction.attrib[name]) for name in ("bodyFallback", "hairFallback")}
            if len(restricted) != len(set(restricted)) or None in fallbacks or fallbacks.intersection(restricted):
                raise ValueError("Invalid coat pair fallback or duplicate restriction")
    elif (mapping.get("schemaVersion") != "1" or groups or skin_groups or hair_groups or restrictions
          or "regionalSeed" in mapping.attrib):
        raise ValueError("Unsupported coat mapping schema")


def _audit_motion_modes(config, entries, inputs, allow_legacy_full_motion):
    flag_names = {'physicsMode', 'tailMotion', 'breastMotion', 'abdomenMotion'}
    groups = [group for group in config.findall('.//group')
              if any(flag.get('name') in flag_names for flag in group.findall('plugins/plugin/conditionFlags/flag'))]
    if not groups:
        return (None,)
    settings = {}
    for group in groups:
        options = group.findall('plugins/plugin')
        flags = [option.findall('conditionFlags/flag') for option in options]
        if (group.get('type') != 'SelectExactlyOne' or len(flags) != 2 or any(len(flag) != 1 for flag in flags) or
                flags[0][0].get('name') != flags[1][0].get('name') or flags[0][0].get('name') in settings):
            raise ValueError('Each motion setting requires one mutually exclusive pair')
        settings[flags[0][0].get('name')] = {
            flag[0].text: option.find('typeDescriptor/type').get('name')
            for flag, option in zip(flags, options, strict=True) if option.find('typeDescriptor/type') is not None}
    breast = set(settings) == {'tailMotion', 'breastMotion'}
    abdomen = set(settings) == {'tailMotion', 'abdomenMotion'}
    defaults = {'off': 'Recommended', 'on': 'Optional'}
    expected = ({flag: defaults for flag in settings} if breast or abdomen else
                {'physicsMode': {'none': 'Recommended', 'fsmp': 'Optional'}})
    if settings != expected:
        raise ValueError('Motion must be opt-in and each disabled option must be the default')
    try:
        _validate_fsmp_rigs(entries, inputs, FSMP_PREFIX, tail_only=True)
    except ValueError:
        if breast or abdomen or not allow_legacy_full_motion:
            raise
        # Compatibility for tools that inspect pinned historical archives.
        _validate_fsmp_rigs(entries, inputs, FSMP_PREFIX)
    if abdomen:
        tail = {name: entries[FSMP_PREFIX + name] for name in (MALE_MOTION_XML, FEMALE_MOTION_XML)}
        only = ABDOMEN_PREFIX + ABDOMEN_XML
        if only not in entries:
            raise ValueError('Missing abdomen-only FSMP configuration')
        variants = _abdomen_rig_variants(inputs, entries[only], tail)
        if any(entries.get(name) != payload for name, payload in variants.items()):
            raise ValueError('Combined FSMP configuration differs from its tail and abdomen rigs')
        return 'none', 'fsmp', *ABDOMEN_MOTION_PREFIXES
    if breast:
        rig, chains = _fsmp_core_chains(inputs)
        combined = BREAST_MOTION_PREFIXES['fsmp-tail-breast'] + FEMALE_MOTION_XML
        if combined not in entries:
            raise ValueError('Missing combined breast and tail FSMP configuration')
        expected_rigs = _breast_rig_variants(entries[combined], entries[FSMP_PREFIX + FEMALE_MOTION_XML],
                                            rig, chains['Female'])
        if any(entries.get(name) != payload for name, payload in expected_rigs.items()):
            raise ValueError('Breast-only and combined FSMP configurations must share the same breast rig')
    return ('none', 'fsmp', *BREAST_MOTION_PREFIXES) if breast else ('none', 'fsmp')


def selection_audit(entries, *, inputs=None, allow_legacy_full_motion=True):
    spec = importlib.util.spec_from_file_location("claw_source_fomod_reader", ROOT.parent / "tools/release-builder/src/build-unified-release.py")
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    config = ET.fromstring(entries["fomod/ModuleConfig.xml"])
    prerequisites = config.findall('moduleDependencies')
    if (len(prerequisites) != 1 or prerequisites[0].get('operator', 'And') != 'And' or
            len(prerequisites[0]) != 1 or prerequisites[0][0].tag != 'fileDependency' or
            prerequisites[0][0].attrib != {'file': 'RaceMenu.esp', 'state': 'Active'} or len(prerequisites[0][0])):
        raise ValueError('The serialized installer must require active RaceMenu.esp')
    required = config.find("requiredInstallFiles")
    extra_base = {APPEARANCE_PATH + name for name in APPEARANCE_FILES} | {MODEL_SWAP_OVERRIDE}
    extra_base.update(matrix_members(entries, "00 Base", matrix_parts.COAT))
    fixed_base = extra_base | {path for path in reader.BASE_RUNTIME if not path.endswith('.nif')}
    player_models = {MESH + "/" + sex + "PlayerWerewolf" + ending
        for sex in ("male", "female") for ending in ("_0.nif", "_1.nif")}
    modes = _audit_motion_modes(config, entries, inputs if inputs is not None else Inputs(),
                                allow_legacy_full_motion)
    motion = modes != (None,)
    if json.loads(entries["00 Base/" + MODEL_SWAP_OVERRIDE]) != []:
        raise ValueError("Elegant model-swap compatibility override must be an empty JSON array")
    audit_external_coats(entries)
    materials = _material_adapter()
    for name, data in entries.items():
        if (name.startswith(MOTION_PREFIX + 'CBPC/') or
                Path(name).name.casefold().startswith(('cbpcmasterconfig', 'cbpconfig', 'cbpcollisionconfig'))):
            raise ValueError('CBPC motion payload is not part of the working installer')
        if (Path(name).suffix.lower() == ".dds" or "textures" in PurePosixPath(name.casefold()).parts
                or data.startswith(b"DDS ")):
            raise ValueError("Texture redistribution is not part of this runtime: " + name)
        if not name.lower().endswith(".nif"):
            continue
        if name.startswith("00 Base/"):
            *_, records = _nif_string_records(materials, data)
            if any(key.strip().lower() == FSMP_HOOK.lower() for key, _ in records.values()):
                raise ValueError("Motion-disabled model contains an FSMP binding: " + name)
        elif name.startswith((FSMP_PREFIX, ABDOMEN_PREFIX)):
            abdomen = name.startswith(ABDOMEN_PREFIX)
            prefix = ABDOMEN_PREFIX if abdomen else FSMP_PREFIX
            base_name = '00 Base/' + name.removeprefix(prefix)
            base = entries.get(base_name)
            if base is None and name.endswith('_1.nif'):
                base = entries.get(base_name.replace('bodywerewolf_1.nif', 'bodywerewolf_0.nif'))
            if base is None:
                raise ValueError('Motion-enabled model has no matching base model: ' + name)
            sex = 'female' if PurePosixPath(name).name.startswith('female') else 'male'
            try:
                validator = _abdomen_model_contract if abdomen else _check_motion_nif
                validator(materials, base, data, sex)
            except (ValueError, IndexError, struct.error) as error:
                raise ValueError(f'Motion-enabled model must bind its own FSMP rig and preserve its base mesh: {name}: {error}') from error
    if required is None or len(required) != 7 + len(extra_base) + len(player_models) - (8 if motion else 0) or any(row.tag != "file" for row in required):
        raise ValueError("Literal serialized FOMOD must contain body/base mappings, four PlayerOnly model aliases and all coat resources")
    rows = []
    for male, family in ((male, female) for male in MALE_FAMILIES for female in FEMALE_FAMILIES):
        folder = f"20 Human Family/{male}-and-{family}"
        selected_parts = matrix_members(entries, folder, matrix_parts.MORPH)
        for host, physics in ((host, mode) for host in (False, True) for mode in modes):
            if host and not any(name.startswith("30 OBody Source/") for name in entries):
                continue
            active = ({"HIMBO.esp"} if male == "HIMBO" else set())
            active |= ({"CBBE.esp"} if family in {"CBBE", "3BA"} else set())
            active |= ({"3BBB.esp"} if family == "3BA" else set())
            active |= ({"BHUNP3BBB.esp"} if family == "BHUNP" else set())
            installed = reader.resolve_selection(config, entries, native=True, male_family=male,
                                                family=family, host=host, additional_active=active, physics=physics)
            expected = reader.BASE_RUNTIME | reader.NATIVE_RUNTIME | {reader.FAMILY_DEST} | extra_base | player_models | (reader.HOST_RUNTIME if host else set())
            models, motion_xml = _motion_sources(physics or 'none')
            expected |= motion_xml.keys()
            if (set(installed) != expected | selected_parts or
                    len(installed) != (12 if host else 10) + len(extra_base) + len(player_models) + len(motion_xml) + len(selected_parts)):
                raise ValueError("Nonminimal/incomplete selected runtime")
            if any(installed[name] != folder + "/" + name for name in selected_parts | {reader.FAMILY_DEST}):
                raise ValueError("Matrix part comes from a different family selection")
            for path in sorted(fixed_base):
                if installed[path] != '00 Base/' + path:
                    raise ValueError('Selected installer source differs from its fixed runtime destination: ' + path)
            for alias in player_models:
                standard = alias.replace("PlayerWerewolf", "bodywerewolf")
                if installed[alias] != installed[standard]:
                    raise ValueError("PlayerOnly alias differs from its matching CLAW body source")
            matrix = ET.fromstring(entries[installed[reader.FAMILY_DEST]])
            selected = {(row.get("sex"), row.get("family")) for row in matrix.findall("Profile")}
            defaults = matrix.find("Defaults")
            ids = {row.get("sex"): row.get("id") for row in matrix.findall("Profile")}
            if (selected != {("male", male), ("female", family)} or len(matrix.findall("Profile")) != 2 or
                    defaults is None or defaults.get("male") != ids["male"] or defaults.get("female") != ids["female"]):
                raise ValueError("Selected body matrices/defaults differ from the independent choices")
            if any(installed[name] != source for name, source in motion_xml.items()):
                raise ValueError('FSMP selection must install each sex-specific XML at its own path')
            for name, source in installed.items():
                if not name.endswith('.nif'):
                    continue
                standard = name.replace('PlayerWerewolf', 'bodywerewolf')
                sex = 'female' if PurePosixPath(standard).name.startswith('female') else 'male'
                model_prefix = models[sex]
                if not source.startswith(model_prefix):
                    raise ValueError('Motion-disabled selection must use the base models' if model_prefix == '00 Base/'
                                     else 'FSMP selection retained an unhooked core model')
                expected_model = model_prefix + standard
                if expected_model not in entries and '00 Base/' + standard not in entries:
                    expected_model = expected_model.replace('bodywerewolf_1.nif', 'bodywerewolf_0.nif')
                if source != expected_model:
                    raise ValueError('Selected body source differs from its sex and weight route: ' + name)
            rows.append({"maleFamily": male, "family": family, "obody": host, **({'physics': physics} if motion else {}), "runtimeFiles": len(installed),
                         "files": [{"path": name, "source": source, "sha256": sha(entries[source])}
                                   for name, source in sorted(installed.items())]})
    used = {item["source"] for row in rows for item in row["files"]}
    extras = set(entries) - used - {"fomod/ModuleConfig.xml", "fomod/info.xml", "README.md"}
    if any(not name.startswith("NOTICES/") for name in extras):
        raise ValueError("Unreferenced installer payload: " + ", ".join(sorted(extras)))
    return rows


def source_reference(own, requested):
    repository = "https://github.com/Vhodnoylogin/claw"
    result = {"repository": repository, "commit": None, "url": repository,
              "localCommitValidated": False, "publicAvailabilityChecked": False}
    if requested is None:
        return result
    if not re.fullmatch(r"[0-9a-f]{40}", requested):
        raise ValueError("Source commit must be a full lowercase Git commit ID")
    kind = subprocess.run(["git", "-C", str(ROOT), "cat-file", "-t", requested], capture_output=True)
    if kind.returncode or kind.stdout.strip() != b"commit":
        raise ValueError("Source commit is not available as a local commit")
    for relative, actual in own.items():
        recorded = subprocess.run(["git", "-C", str(ROOT), "show", requested + ":" + relative],
                                  capture_output=True)
        if recorded.returncode or recorded.stdout.replace(b"\r\n", b"\n") != actual.replace(b"\r\n", b"\n"):
            raise ValueError("Source commit differs from validated build source: " + relative)
    result.update(commit=requested, url=repository + "/tree/" + requested, localCommitValidated=True)
    return result


def runtime_notices(licenses, review):
    entries, excluded, aliases, seen = {}, {}, {}, {}
    source_extensions = {".h", ".hpp", ".cpp", ".c", ".py", ".ps1", ".psc", ".cmake"}
    internal_records = {"NOTICES/CLAW-donor-permission-record.md", "NOTICES/OBODY-API-NOTICE.md"}
    for name in sorted(licenses, key=lambda value: (not value.startswith("NOTICES/"), value)):
        data = licenses[name]
        if Path(name).suffix.lower() in source_extensions or name in internal_records:
            excluded[name] = "Source/header or internal authoring record retained in external validation only"
            continue
        digest = sha(data)
        if digest in seen:
            aliases[name] = seen[digest]
            continue
        destination = "NOTICES/" + name.removeprefix("NOTICES/")
        if destination in entries and entries[destination] != data:
            raise ValueError("Conflicting normalized notice destination: " + destination)
        entries[destination] = data
        seen[digest] = destination
    commonlib_license = review["commonlib"]["license"]
    if sha(licenses[commonlib_license]) not in seen:
        raise ValueError("The reviewed CommonLib license must be included in runtime notices")
    entries["NOTICES/THIRD-PARTY.txt"] = (
        "CLAW uses CommonLibSSE-NG and its dependencies. Their license notices are included here.\n"
        "CommonLib source: " + review["commonlib"]["repository"] + "/tree/" + review["commonlib"]["commit"] + "\n"
        "RaceMenu/SKEE interface by expired6978:\n"
        "https://github.com/expired6978/SKSE64Plugins/blob/9ebcb733e17be695f994cd2e9cc383043446bc02/skee64/IPluginInterface.h\n"
        "OBody NG public interface:\n"
        "https://github.com/Aietos/OBody-NG/blob/13513609145313f721970c2ebe113290f6add6e8/include/API/API.h\n"
    ).encode("utf-8")
    return entries, {"excludedSourceInputs": excluded, "identicalLicenseAliases": aliases}


def build(*, native_dll, bodies_dir, game_esp, native_pex, source_companion_dir,
          commonlib_commit, out, obody_esp=None, obody_pex=None, version=VERSION, source_commit=None,
          cbpc_motion_build=None, fsmp_motion_build=None, fsmp_breast_xml=None, fsmp_abdomen_build=None):
    original_output = Path(out).absolute()
    if any(part.exists() and (part.is_symlink() or part.is_junction()) for part in (original_output, *original_output.parents)):
        raise ValueError("Linked output ancestry refused")
    output = Path(out).resolve()
    target = (ROOT / "target").resolve()
    if output.exists() or target not in output.parents:
        raise ValueError("Choose a new output directory below ignored target/")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2,3}", version):
        raise ValueError("Use an numeric product version")
    if (obody_esp is None) != (obody_pex is None):
        raise ValueError("OBody host ESP and PEX must be supplied together")
    if cbpc_motion_build is not None:
        raise ValueError('CBPC motion remains research-only and cannot be included in the working installer; supply --fsmp-motion-build alone')
    motion = fsmp_motion_build is not None
    breast_motion = fsmp_breast_xml is not None
    abdomen_motion = fsmp_abdomen_build is not None
    if breast_motion and not motion:
        raise ValueError('Breast motion requires --fsmp-motion-build for the exact body bindings')
    if abdomen_motion and not motion:
        raise ValueError('Abdomen motion requires --fsmp-motion-build for the exact body bindings')
    if abdomen_motion and breast_motion:
        raise ValueError('Choose one independent FSMP effect alongside tail motion')
    inputs = Inputs()
    inputs.read(ROOT / "src/python/build-tools/player_only_materials.py")
    materials = _material_adapter()
    material_adaptations = {}
    core_inputs, core_bodies = {}, {}
    entries = {"00 Base/CLAW.esp": inputs.runtime(game_esp, b"TES4", "game ESP"),
               "10 Native/SKSE/Plugins/CLAWDistribution.dll": inputs.runtime(native_dll, b"MZ", "native DLL"),
               "10 Native/Scripts/CLAWDistributionNative.pex": inputs.runtime(native_pex, b"\xfa\x57\xc0\xde", "native PEX")}
    for sex in ("male", "female"):
        body = {}
        for ending in ("_0.nif", "_1.nif", ".tri"):
            name = sex + "bodywerewolf" + ending
            body[ending] = inputs.runtime(Path(bodies_dir) / name, b"PIRT" if ending == ".tri" else b"Gamebryo", name)
            role = sex + ('Tri' if ending == '.tri' else ending[1])
            core_inputs[role] = body[ending]
            if ending != ".tri":
                body[ending], material_adaptations[name] = materials.adapt_nif(body[ending])
                core_bodies[role] = body[ending]
        for ending, data in body.items():
            if ending == "_1.nif" and data == body["_0.nif"]:
                continue
            entries["00 Base/" + MESH + "/" + sex + "bodywerewolf" + ending] = data
    motion_review = {}
    if motion:
        files, motion_review['fsmp'] = _motion_payload(
            inputs, fsmp_motion_build, 'fsmp', core_inputs, core_bodies, materials,
            allow_without_breast=abdomen_motion)
        for name, data in files.items():
            if name.endswith('.nif'):
                if 'PlayerWerewolf' in name: continue
                if name.endswith('_1.nif') and data == files[name.replace('_1.nif', '_0.nif')]: continue
            entries[FSMP_PREFIX + name] = data
        if breast_motion:
            breast_input = inputs.read(fsmp_breast_xml)
            rig, chains = _fsmp_core_chains(inputs)
            variants = _breast_rig_variants(breast_input, files[FEMALE_MOTION_XML], rig, chains['Female'])
            entries.update(variants)
            motion_review['fsmp']['breastProfiles'] = {
                'inputSha256': sha(breast_input), 'payloadSha256': {name: sha(data) for name, data in variants.items()}}
        if abdomen_motion:
            variants, motion_review['fsmp']['abdomenProfiles'] = _abdomen_payload(
                inputs, fsmp_abdomen_build, core_inputs, core_bodies, materials, files)
            entries.update(variants)
    anatomy_visibility = _hide_optional_anatomy(inputs, entries)
    if obody_esp is not None:
        entries["30 OBody Source/CLAW - OBody Integration.esp"] = inputs.runtime(obody_esp, b"TES4", "OBody ESP")
        entries["30 OBody Source/Scripts/CLAWOBodySourceHost.pex"] = inputs.runtime(obody_pex, b"\xfa\x57\xc0\xde", "OBody PEX")
    def add_matrix(folder, name, data):
        prefix = folder + "/" + APPEARANCE_PATH
        _, parts = matrix_parts.resolve(data, lambda item: inputs.read(ROOT / matrix_parts.CONFIG / item))
        entries[prefix + name] = data
        entries.update({prefix + item: raw for item, raw in parts.items()})

    matrix = inputs.read(ROOT / matrix_parts.CONFIG / matrix_parts.MORPH)
    for male in MALE_FAMILIES:
        for family in FEMALE_FAMILIES:
            add_matrix(f"20 Human Family/{male}-and-{family}", matrix_parts.MORPH, profiles(matrix, family, male))
    for name in APPEARANCE_FILES:
        data = inputs.read(ROOT / appearance_source(name))
        if name == matrix_parts.COAT:
            add_matrix("00 Base", name, data)
        else:
            entries["00 Base/" + APPEARANCE_PATH + name] = data
    entries["00 Base/" + MODEL_SWAP_OVERRIDE] = inputs.read(ROOT / MODEL_SWAP_SOURCE)
    template = ROOT / "resources/publication/unified-installer"
    entries["fomod/ModuleConfig.xml"] = installer(inputs.read(template / "ModuleConfig.xml"), entries, motion=motion,
                                                  breast_motion=breast_motion, abdomen_motion=abdomen_motion)
    info = ET.fromstring(inputs.read(template / "info.xml"))
    info.find("Name").text = NAME
    info.find("Version").text = version
    entries["fomod/info.xml"] = ET.tostring(info, encoding="utf-8", xml_declaration=False)
    own, native_sources, commit, source_selection = tracked_source(
        inputs, obody_esp is not None, include_motion=motion, include_abdomen=abdomen_motion)
    native_sha = sha(entries["10 Native/SKSE/Plugins/CLAWDistribution.dll"])
    external, licenses, review = companion(inputs, source_companion_dir, native_sha, native_sources, commonlib_commit)
    validate_no_nested_archives(external)
    reference = source_reference(own, source_commit)
    notices, notice_selection = runtime_notices(licenses, review)
    entries.update(notices)
    motion_instructions = b'This core archive does not include motion physics.'
    if motion:
        if abdomen_motion:
            motion_instructions = (b'Choose tail and abdomen motion independently on the Werewolf motion page. '
                                   b'Both default to Off and apply to both sexes. '
                                   b'Experimental abdomen motion requires a Faster HDT-SMP build with '
                                   b'parent-relative writeback for the CLAW abdomen driver. ')
        elif breast_motion:
            motion_instructions = (b'Choose the tail and breast settings independently on the Werewolf motion page. '
                                   b'Both default to Off. Tail motion applies to both sexes and breast motion to female werewolves. ')
        else:
            motion_instructions = (b'Choose None or Faster HDT-SMP on the Werewolf motion page. '
                                   b'None is the default. FSMP adds tail motion. ')
        motion_instructions += (
            b'Install the matching [Faster HDT-SMP](https://www.nexusmods.com/skyrimspecialedition/mods/57339) provider separately '
            b'before enabling either effect. Replace the previous CLAW installation when switching options, and disable older CLAW '
            b'motion mods. Contact colliders, VR body and the optional anatomy add-on are separate.')
    entries["README.md"] = inputs.read(ROOT / RUNTIME_README).replace(
        b"@SOURCE_URL@", reference["url"].encode("ascii")).replace(b"@VERSION@", version.encode("ascii")).replace(
        b'@MOTION_INSTRUCTIONS@', motion_instructions)
    validate_no_nested_archives(entries)
    packed = zip_bytes(entries)
    readback = read_zip(packed)
    if readback != entries:
        raise ValueError("Literal ZIP/readback installation differs from the recorded payload")
    selections = selection_audit(readback, inputs=inputs, allow_legacy_full_motion=False)
    receipt = {"schemaVersion": 1, "status": "packaged-explicit-build-inputs-not-game-qualified-not-published",
               "name": NAME, "version": version, "sourceCommit": reference["commit"],
               "sourceCheckoutHead": commit, "sourceReference": reference, "nativeDllSha256": native_sha,
               "sourceWorktreeHasTrackedChanges": source_selection["worktreeHasTrackedChanges"],
               "commonlibCommit": commonlib_commit, "selections": selections,
               "sourceFilesIncluded": 0, "packageLayout": "runtime-results-only", "noticeFiles": len(notices),
               "sourceFilesValidatedExternally": len(own) + len(external),
               "nestedArchivePayloads": False,
               "sourceSelection": source_selection,
               "runtimeInputsCompiledByThisCommand": False, "gameOrManagerExecuted": False,
               "runtimeInputProvenance": inputs.runtime_roles,
               "playerOnlyMaterialAdaptations": material_adaptations,
               "optionalAnatomyVisibilityEdits": anatomy_visibility,
               **({'motionProviders': motion_review} if motion else {}),
               "historicalArchiveUsedAsSource": False, "iniInstalled": False,
               "configuration": "canonical MorphLinks.xml family defaults; runtime has no INI reader",
               "texturePayloads": 0, "appearanceFiles": list(APPEARANCE_FILES),
               "payloads": {name: {"sha256": sha(data), "bytes": len(data)} for name, data in sorted(entries.items())}}
    validate_no_nested_archives(readback)
    inputs.verify()
    output.mkdir(parents=True, exist_ok=False)
    archive = output / ARCHIVE_NAME
    archive.write_bytes(packed)
    receipt.update(archive=str(archive), sha256=sha(packed), bytes=len(packed), archiveFiles=len(entries),
                   inputs={str(path): {"sha256": sha(data), "bytes": len(data)} for path, data in inputs.records.items()})
    (output / "build-receipt.json").write_bytes(encoded(receipt))
    (output / "source-validation.json").write_bytes(encoded({"schemaVersion": 1, "review": review,
        "sourceReference": reference, "noticeSelection": notice_selection, "sourceIncludedInGameArchive": False,
        "validatedFiles": {**{name: {"sha256": sha(data), "bytes": len(data)} for name, data in own.items()},
                           **{"dependencies/" + name: {"sha256": sha(data), "bytes": len(data)} for name, data in external.items()}}}))
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("native-dll", "bodies-dir", "game-esp", "native-pex", "source-companion-dir", "out"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--commonlib-commit", required=True)
    parser.add_argument("--obody-esp", type=Path)
    parser.add_argument("--obody-pex", type=Path)
    parser.add_argument('--cbpc-motion-build', type=Path, help='Rejected: CBPC authoring remains research-only, outside the working installer')
    parser.add_argument('--fsmp-motion-build', type=Path, help='Explicit fsmp-motion-build.json adds the None/Faster HDT-SMP installer choice')
    parser.add_argument('--fsmp-breast-xml', type=Path,
                        help='Explicit breast-only or matching tail-and-breast XML enables independent FSMP settings')
    parser.add_argument('--fsmp-abdomen-build', type=Path,
                        help='Verified abdomen trial.json enables independent tail and abdomen selections')
    parser.add_argument("--version", default=VERSION)
    parser.add_argument("--source-commit", help="Optional exact local commit matching reviewed source; verify public availability before publishing")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(build(**vars(args)), indent=2))
    except (OSError, ValueError, KeyError, ET.ParseError, subprocess.CalledProcessError) as error:
        parser.exit(2, "CLAW source package: " + str(error) + "\n")


if __name__ == "__main__":
    main()
