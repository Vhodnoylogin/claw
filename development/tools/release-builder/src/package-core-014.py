"""Assemble one CLAW SE core archive from the pinned 0.13 template."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from itertools import product
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
from runpy import run_path
import stat
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

MAIN = Path(__file__).resolve().parents[3] / "claw"
sys.path.insert(0, str(MAIN / "src/python/build-tools"))
import matrix_parts

CPP = MAIN / "src/cpp"
STOCK = CPP / "stock-fsmp"
RC_README = Path(__file__).resolve().parents[1] / "resources/RC-README.md"
NOTICE_FILES = ("FSMP-LICENSE", "FSMP-EXCEPTIONS", "Bullet-LICENSE")
MESH = "Meshes/Actors/WerewolfBeast/Character Assets"
GRAVITY = "Meshes/Actors/WerewolfBeast/CLAW/Gravity"
NATIVE = "10 Native/SKSE/Plugins/CLAWDistribution.dll"
READER = "40 Motion/Stock FSMP support/SKSE/Plugins/CLAWStockFsmpMatrixReader.dll"
MOVEMENT = ("abdomenMotion", "breastMotion")
CORE_VERSION = re.compile(r"0\.14\.0(?:-dev|-rc[1-9]\d*)?|0\.15\.0(?:-(?:dev\.|rc)[1-9]\d*)?")
FOMOD = run_path(str(Path(__file__).with_name("build-unified-release.py")))["resolve_selection"]
NO_RUNTIME_SUFFIXES = {".dds", ".log", ".py", ".cpp", ".h", ".exe", ".obj", ".pdb", ".zip", ".7z"}
SOURCE_NIFS = {
    "female": ("00 Base", "40 Motion/Anatomy mesh", "40 Motion/FSMP Abdomen"),
    "male": ("00 Base", "40 Motion/FSMP Abdomen"),
}

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def public_script(path):
    """Remove build-machine details from a Skyrim PEX, leaving its timestamp and payload intact."""
    raw = path.read_bytes()
    require(raw[:8] == bytes.fromhex("fa57c0de03020001"), f"Unsupported Skyrim PEX header: {path.name}")
    offset = 16
    fields = []
    for _ in range(3):
        require(offset + 2 <= len(raw), "Truncated PEX metadata")
        size, = struct.unpack_from(">H", raw, offset)
        offset += 2
        fields.append(raw[offset:offset + size])
        offset += size
    require(offset < len(raw), "Missing PEX payload")
    name = path.with_suffix(".psc").name.encode("ascii")
    require(fields[0].replace(b"\\", b"/").split(b"/")[-1] == name, "Unexpected PEX source")
    # Three length-prefixed strings: source, user and computer.
    path.write_bytes(raw[:16] + struct.pack(">H", len(name)) + name + bytes(4) + raw[offset:])

def content(path):
    with path.open("rb") as stream:
        return {"bytes": path.stat().st_size, "sha256": file_digest(stream, "sha256").hexdigest()}

def pinned(spec):
    path = Path(spec["path"]).resolve(strict=True)
    require(path.is_file() and content(path)["sha256"] == spec["sha256"], f"Pin differs: {path}")
    return path

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")

def relative(name, *, allow_empty=False):
    if allow_empty and name == "":
        return PurePosixPath(".")
    parts = name.split("/")
    require(parts and all(part not in ("", ".", "..") for part in parts) and not PureWindowsPath(name).drive
            and "\\" not in name and ":" not in name, f"Unsafe archive member: {name}")
    return PurePosixPath(name)

def seven(tool, *args, cwd=None):
    command = subprocess.run([str(tool), *map(str, args)], cwd=cwd, check=False, capture_output=True)
    require(command.returncode == 0, command.stderr.decode("utf-8", "replace") + command.stdout.decode("utf-8", "replace"))
    return command.stdout.decode("utf-8", "strict")

def archive_inventory(tool, archive):
    details = "\n".join(seven(tool, "l", "-slt", "-sccUTF-8", archive).splitlines())
    rows = details.split("----------", 1)[1].strip().split("\n\n")
    seen = set()
    for row in rows:
        fields = dict(line.split(" = ", 1) for line in row.splitlines() if " = " in line)
        name = relative(fields["Path"].replace("\\", "/")).as_posix().casefold()
        require(name not in seen and not fields.get("Symbolic Link") and not fields.get("Hard Link"),
                "Archive aliases another member or contains a link")
        seen.add(name)
    return seen

def tree(folder):
    result, seen = {}, set()
    for p in folder.rglob("*"):
        name = relative(p.relative_to(folder).as_posix()).as_posix()
        reparse = getattr(p.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        require(not p.is_symlink() and not reparse and name.casefold() not in seen, f"Invalid archive path {name}")
        seen.add(name.casefold())
        if p.is_file():
            require(p.suffix.casefold() not in NO_RUNTIME_SUFFIXES, f"Non-runtime member: {name}")
            result[name] = content(p)
        else:
            require(p.is_dir(), f"Unsupported archive member: {name}")
    return result, seen

def x64_dll(path):
    byte = path.read_bytes()
    require(len(byte) >= 64 and byte[:2] == b"MZ", "Missing PE DOS signature")
    offset, = struct.unpack_from("<I", byte, 0x3C)
    require(offset + 26 <= len(byte) and byte[offset:offset + 4] == b"PE\0\0", "Missing PE signature")
    machine, = struct.unpack_from("<H", byte, offset + 4)
    flags, optional_magic = struct.unpack_from("<HH", byte, offset + 22)
    require(machine == 0x8664 and flags & 0x2000 and optional_magic == 0x20B, "Expected x64 PE32+ DLL")

def changed_geometry(root, report):
    require(report["status"] == "offline-core-chest-split-verified", "The split geometry has no offline acceptance")
    changed = {}
    for sex, expected_routes in SOURCE_NIFS.items():
        data = report["sexes"][sex]
        tri = relative(data["triPath"]).as_posix()
        require(tri == f"assets/00 Base/{MESH}/{sex}bodywerewolf.tri", f"Wrong {sex} TRI path")
        changed[tri.removeprefix("assets/")] = pinned({"path": root / tri, "sha256": data["triSha256"]})
        require(set(data["bodyVariants"]) == set(expected_routes), f"Incomplete {sex} variants")
        for route in expected_routes:
            asset = data["bodyVariants"][route]
            model = relative(asset["path"]).as_posix()
            require(model == f"assets/{route}/{MESH}/{sex}bodywerewolf_0.nif", f"Wrong {sex} model path")
            shapes = asset["readback"]["shapes"]
            require({"head", "body_CLAWChest"} <= shapes.keys(), f"Missing split torso on {model}")
            changed[model.removeprefix("assets/")] = pinned({"path": root / model, "sha256": asset["sha256"]})
    return changed

def se_installer(folder, *, matched=False):
    """Project the pinned template onto the four SE gravity choices in temporary staging."""
    path = folder / "fomod/ModuleConfig.xml"
    module = ET.parse(path)
    groups = module.find("installSteps/installStep[@name='Werewolf motion']/optionalFileGroups")
    require(groups is not None and [g.get("name") for g in groups] ==
            ["Tail motion", "Abdomen motion", "Breast motion"], "Unexpected parent physics options")
    groups.remove(groups[0])
    patterns = module.find("conditionalFileInstalls/patterns")
    for pattern in list(patterns):
        deps = pattern.find("dependencies")
        tail = deps.find("flagDependency[@flag='tailMotion']")
        if tail is None:
            continue
        require(tail.get("value") in ("on", "off"), "Unknown tail switch")
        if tail.get("value") == "on":
            patterns.remove(pattern)
            continue
        deps.remove(tail)
        # The stock reader switches the world model only after FSMP has
        # initialized. Unmodified Skyrim must always see the static bodies.
        files = pattern.find("files")
        for entry in files.findall("file"):
            source, target = entry.get("source"), entry.get("destination")
            if not source.startswith("40 Motion/") or not target.endswith(".nif"):
                continue
            entry.set("source", "00 Base/" + source[source.index(MESH):])
            if "bodywerewolf" in target:
                ET.SubElement(files, "file", source=source, destination=f"{GRAVITY}/{Path(target).name}")
    for plugin in groups.findall("group/plugins/plugin"):
        flag = plugin.find("conditionFlags/flag")
        if flag.text != "on":
            continue
        if matched:
            effect = {
                "abdomenMotion": "Your werewolf's belly sags under its own weight and settles after you move. Works for both sexes.",
                "breastMotion": "Your female werewolf's chest moves with gravity and settles after you move.",
            }[flag.get("name")]
            plugin.find("description").text = (
                effect + " Requires the SE build and Faster HDT-SMP 4.1.1 for your game. "
                "Without a supported solver the standard body stays active. Leave this off in VR."
            )
        else:
            plugin.find("description").text += (
                " Requires Skyrim SE 1.7.104 and a supported Faster HDT-SMP 4.1.1 build."
                " CLAW keeps the ordinary body when the provider is unavailable.")
    ET.indent(module)
    module.write(path, encoding="utf-8", xml_declaration=True)
    # Remove unselected source variants too. Never touch the template or the original split.
    used = {row.get("source") for row in module.findall(".//file")}
    removed = set()
    for p in sorted((folder / "40 Motion").rglob("*"), reverse=True):
        name = p.relative_to(folder).as_posix()
        if p.is_file() and name not in used:
            p.unlink()
        elif p.is_dir() and not any(p.iterdir()):
            p.rmdir()
        else:
            continue
        removed.add(name)
    return removed


def check_installer(folder, members, changed, *, host_member="CLAW - OBody Integration.esp"):
    module = ET.parse(folder / "fomod/ModuleConfig.xml")
    require(module.find("./moduleDependencies[@operator='And']/fileDependency[@file='RaceMenu.esp'][@state='Active']") is not None,
            "Missing RaceMenu hard gate")
    require("tailMotion" not in ET.tostring(module.getroot(), encoding="unicode"),
            "Unexpected tail option in the SE installer")
    for flag in MOVEMENT:
        group = module.find(f".//group[@name='{flag.removesuffix('Motion').title()} motion']")
        require(group is not None and group.get("type") == "SelectExactlyOne" and
                [(p.findtext(f"conditionFlags/flag[@name='{flag}']"), p.find("typeDescriptor/type").get("name"))
                 for p in group.findall("plugins/plugin")] == [("off", "Recommended"), ("on", "Optional")],
                f"Invalid installer default for {flag}")
    for file in module.findall(".//file"):
        source, dest = file.get("source"), file.get("destination")
        relative(source); relative(dest, allow_empty=True)
        require(source in members, f"Missing FOMOD source: {source}")
    for section in module.findall(".//folder"):
        source, dest = section.get("source"), section.get("destination")
        require((folder / relative(source)).is_dir(), f"Missing FOMOD folder: {source}")
        relative(dest, allow_empty=True)
    aliases = {f"{MESH}/{sex}{part}_{weight}.nif": sex
               for sex in ("female", "male") for part in ("bodywerewolf", "PlayerWerewolf") for weight in range(2)}
    routes = {}
    for node in module.findall("conditionalFileInstalls/patterns/pattern"):
        flags = {r.get("flag"): r.get("value") for r in node.findall("dependencies/flagDependency")}
        if not set(MOVEMENT) <= flags.keys():
            continue
        selection = tuple(flags[name] for name in MOVEMENT)
        require(selection not in routes, f"Duplicate motion route: {selection}")
        files = node.findall("files/file")
        destinations = {r.get("destination"): r.get("source") for r in files}
        require(len({s.casefold() for s in destinations}) == len(files), "Duplicate motion destination")
        require(aliases.keys() <= destinations.keys(), f"Missing player or NPC alias: {selection}")
        for dest, sex in aliases.items():
            source = destinations[dest]
            require(source in changed and source.endswith(f"/{sex}bodywerewolf_0.nif"), f"Unsplit or wrong model: {dest}")
        reader_dest = "SKSE/Plugins/CLAWStockFsmpMatrixReader.dll"
        require(destinations.get(reader_dest) == (READER if "on" in selection else None),
                f"Unexpected stock FSMP wrapper in route {selection}")
        expected = set(aliases)
        if "on" in selection:
            expected.update((reader_dest, "SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWAnatomyFemale.xml"))
        if selection[0] == "on":
            expected.add("SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWAbdomenTrial.xml")
        for dest, sex in aliases.items():
            require(destinations[dest] == f"00 Base/{MESH}/{sex}bodywerewolf_0.nif", "Missing static fallback")
        for sex in ("female", "male"):
            if selection[0] == "on" or sex == "female" and selection[1] == "on":
                prefix = "40 Motion/Anatomy mesh" if sex == "female" else "40 Motion/FSMP Abdomen"
                for weight in (0, 1):
                    dest = f"{GRAVITY}/{sex}bodywerewolf_{weight}.nif"
                    expected.add(dest)
                    require(destinations.get(dest) == f"{prefix}/{MESH}/{sex}bodywerewolf_0.nif",
                            "Wrong private gravity model")
        require(destinations.keys() == expected, "Unexpected physics payload")
        routes[selection] = destinations
    require(set(routes) == set(product(("off", "on"), repeat=2)), "Expected four gravity choices")
    motion = {name for name in members if name.startswith("40 Motion/")}
    require(motion == {name for files in routes.values() for name in files.values() if name.startswith("40 Motion/")},
            "Unexpected unused motion resource")
    hosts = (False, True) if host_member else (False,)
    for switches, files in routes.items():
        for male, female, host in product(("HIMBO", "Vanilla"), ("CBBE", "3BA", "BHUNP", "UNP", "Vanilla"), hosts):
            installed = install_selection(module, members, switches, male, female, host)
            require(all(installed.get(dest) == src for dest, src in files.items()) and
                    {v for v in installed.values() if v in motion} == set(files.values()) & motion,
                    "Resolved FOMOD installation differs from its gravity route")
            require(installed.get("SKSE/Plugins/CLAW/MorphLinks.xml") ==
                    f"20 Human Family/{male}-and-{female}/SKSE/Plugins/CLAW/MorphLinks.xml"
                    and (host_member in installed) == host, "Incorrect human family or host")
            if not host_member:
                require("Scripts/CLAWOBodySourceHost.pex" in installed and "SEQ/CLAW.seq" in installed
                        and {k for k in installed if k.lower().endswith(".esp")} == {"CLAW.esp"},
                        "Missing integrated OBody host or additional plugin")
    return {"/".join(k): v for k, v in routes.items()}


def install_selection(module, members, switches, male="HIMBO", female="3BA", host=False):
    markers = {"CBBE": ["CBBE.esp"], "3BA": ["CBBE.esp", "3BBB.esp"], "BHUNP": ["BHUNP3BBB.esp"]}.get(female, [])
    if male == "HIMBO":
        markers.append("HIMBO.esp")
    return FOMOD(module, members, native=True, male_family=male, family=female, host=host, obody=host,
                 additional_active=markers, physics=motion_name(switches))


def motion_name(switches):
    require(all(v in {"on", "off"} for v in switches), "Unknown motion selection")
    effects = [flag.removesuffix("Motion") for flag, v in zip(MOVEMENT, switches, strict=True) if v == "on"]
    return "fsmp-" + "-".join(effects) if effects else "none"

def damp_motion(stage):
    """Adjust only vertical relative velocity damping on the four surviving SE routes."""
    baseline = {r["xml"]: r["dampedXml"] for r in read(STOCK / "ROUTE-PINS.json")
                if "dampedXml" in r and not r["variants"][0].endswith("-zero")}
    changed = set()
    for path in (stage / "40 Motion").rglob("*.xml"):
        before = path.read_bytes()
        target = baseline.pop(sha256(before).hexdigest(), None)
        require(target, f"Unexpected or repeated motion profile: {path.name}")
        rig = ET.fromstring(before)
        for joint in rig.findall("generic-constraint"):
            joint.find("linearDamping").set("z", "0.8")
        after = ET.tostring(rig, encoding="utf-8", xml_declaration=True) + b"\n"
        require(sha256(after).hexdigest() == target, f"Unreviewed motion settings: {path.name}")
        path.write_bytes(after)
        changed.add(path.relative_to(stage).as_posix())
    require(not baseline and len(changed) == 4, "Incomplete motion profiles")
    return changed


MOTION_RELEASES = {14: ("xml", 3), 15: ("dampedXml", 4), 16: ("settledXml", 5)}


def check_reader_routes(routes, members, *, core_minor=14):
    """Join the installed XML and both NIF endpoints to the reader's compiled table."""
    table = (STOCK / "RoutePins.inc").read_text(encoding="utf-8")
    key_xml, _ = MOTION_RELEASES[core_minor]
    source = (STOCK / "Plugin.cpp").read_text(encoding="utf-8")
    static = [members[f"00 Base/{MESH}/{sex}bodywerewolf_0.nif"]["sha256"] for sex in ("male", "female")]
    require(re.search(r'const auto baseline = male \? "' + static[0] + r'"\s*:\s*"' + static[1] + '"', source),
            "Static fallback differs from the stock reader's model pins")
    variants = {(x["male"], name): x for x in read(STOCK / "ROUTE-PINS.json") for name in x["variants"]}
    counts = 0
    for key, files in routes.items():
        switches = key.split("/")
        abdomen, breast = (int(v == "on") for v in switches)
        variant = motion_name(switches)
        for sex, mask, xml in (("female", 3 * abdomen + 12 * breast, "CLAWAnatomyFemale.xml"),
                               ("male", abdomen, "CLAWAbdomenTrial.xml")):
            if not mask:
                continue
            config = files[f"SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/{xml}"]
            endpoints = [files[f"{GRAVITY}/{sex}bodywerewolf_{i}.nif"] for i in (0, 1)]
            hashes = [members[p]["sha256"] for p in [config, *endpoints]]
            route = variants[sex == "male", variant]
            require(mask == route["roleMask"] and hashes == [route[k] for k in (key_xml, "nif0", "nif1")],
                    f"Unexpected motion data for {key} {sex}")
            entry = "RoutePin{" + ", ".join([str(sex == "male").lower(), str(mask),
                                              *(f'"{h}"' for h in hashes)]) + "}"
            require(table.count(entry) == 1, f"No matching FSMP reader route for {key} {sex}")
            counts += 1
    require(counts == 5, "Missing stock anatomy routes")

def check_rc_binaries(runtime, reader, *, core_minor=14):
    """Read the real SKSE exports without loading either DLL."""
    tools = run_path(str(Path(__file__).with_name("package-distribution.py")))
    result = {}
    for path in (runtime, reader):
        record = tools["pe_metadata"](path)
        require(record and record["pluginName"] == path.stem, f"Unexpected SKSE identity: {path.name}")
        result[path.stem] = record
    _, reader_patch = MOTION_RELEASES[core_minor]
    require(result[runtime.stem]["pluginVersionPacked"] == core_minor << 16,
            f"Expected CLAW 0.{core_minor}.0 in SKSE metadata")
    require(result[reader.stem]["pluginVersionPacked"] == reader_patch << 4,
            f"Expected provider-gated FSMP reader 0.0.{reader_patch}")
    for record in result.values():
        if core_minor >= 15:
            tools["check_edition"](record, "SE")
            continue
        # Only the historical 0.14.0 pair was shipped with an explicit runtime list.
        versions = record["compatibleVersionsPacked"]
        require(0x01070680 in versions and not set(versions) - {
            0, 0x01050610, 0x01062800, 0x01062930, 0x01064920, 0x010649B0, 0x01070680},
            "Expected Skyrim SE versions only")
    return result

def release_text(stage, version, readme):
    """Keep the reviewed install choices intact and replace obsolete version/source text."""
    module = stage / "fomod/ModuleConfig.xml"
    original = module.read_bytes()
    old = b" 0.13.0</moduleName>"
    require(original.count(old) == 1, "Template FOMOD module name differs")
    module.write_bytes(original.replace(old, f" {version}</moduleName>".encode()))
    require(ET.parse(module).findtext("moduleName").endswith(" " + version), "Installer name mismatch")
    require(readme == RC_README.read_bytes() and readme.count(b"@VERSION@") == 1, "Expected reviewed RC instructions")
    if matched_version(version):
        # Preserve the original 0.14.0 instructions when reproducing that release.
        start = readme.index(b"Both options require")
        end = readme.index(b"The standard models", start)
        readme = (readme[:start] +
                  b"Both options need a compatible build of **Faster HDT-SMP 4.1.1** for Skyrim SE.\n"
                  b"Choose the one your CPU supports (No AVX, AVX, AVX2 or AVX512).\n"
                  b"Install SKSE and Address Library for your game version.\n\n" + readme[end:])
        readme = readme.replace(
            b"## Optional motion",
            b"## Optional motion\n\n"
            b"In 0.15.0 the belly and chest settle more gently after movement. "
            b"The resting shape and the amount of sag are unchanged. "
            b"For Skyrim VR, leave both options off and use the matching VR Body add-on.",
        )
    (stage / "README.md").write_bytes(readme.replace(b"@VERSION@", version.encode()))
    upstream = {item["file"]: item["sha256"] for item in read(STOCK / "UPSTREAM.json")}
    for name in NOTICE_FILES:
        path = "upstream/" + name
        data = (STOCK / path).read_bytes().replace(b"\r\n", b"\n")
        require(sha256(data).hexdigest() == upstream[path], f"Modified upstream notice: {name}")
        with (stage / "NOTICES" / name).open("xb") as stream:
            stream.write(data)
    return {"NOTICES/" + name for name in NOTICE_FILES}

def native_image(name, pair):
    artifact = pinned(pair["image"])
    record = read(pinned(pair["compileReceipt"]))
    require(artifact.name == PurePosixPath(name).name, f"Wrong DLL for {name}")
    require(record["sha256"] == pair["image"]["sha256"] and type(record["bytes"]) is int
            and record["bytes"] == artifact.stat().st_size, f"DLL build receipt differs for {name}")
    x64_dll(artifact)
    return artifact, record

def verify_archive(tool, stage, archive, checked, expected_tree, stage_names):
    seven(tool, "a", "-t7z", "-mx=9", "-ms=on", "-mmt=1", "-mtm=off", "-mta=off", "-mtc=off",
          "-bd", archive, ".", cwd=stage)
    seven(tool, "t", "-bd", archive)
    require(archive_inventory(tool, archive) == stage_names, "Rebuilt archive names differ")
    seven(tool, "x", "-y", "-bd", f"-o{checked}", archive)
    require(tree(checked) == (expected_tree, stage_names), "Rebuilt archive round trip differs")


def matrix_inputs():
    base = MAIN / matrix_parts.CONFIG
    result = {}
    for name in (matrix_parts.MORPH, matrix_parts.COAT):
        result[name] = data = (base / name).read_bytes()
        _, parts = matrix_parts.resolve(data, lambda ref: (base / ref).read_bytes())
        require(parts, f"Expected indexed matrix {name}")
        result.update(parts)
    return result


def matrix_hashes(inputs):
    return {name: sha256(data).hexdigest() for name, data in inputs.items()}


def stage_matrices(stage, hashes):
    """Retain every selected profile, default and ordered rule in the frozen parent."""
    inputs = matrix_inputs()
    require(matrix_hashes(inputs) == hashes, "Matrix inputs changed after preparation")
    folder = "SKSE/Plugins/CLAW"
    coat = stage / "00 Base" / folder / matrix_parts.COAT
    families = sorted(stage.glob(f"20 Human Family/*/{folder}/{matrix_parts.MORPH}"))
    require(len(families) == 10, "Expected all ten parent family selections")
    edits, additions, directories = {"fomod/ModuleConfig.xml"}, set(), set()
    module = stage / "fomod/ModuleConfig.xml"
    config = module.read_bytes()
    marker = b"  </requiredInstallFiles>"
    require(config.count(marker) == 1, "Unexpected parent installer")
    extra_files = []
    for path in [coat, *families]:
        parent = matrix_parts.load(path)
        index = inputs[path.name]
        if path != coat:
            selected = ET.fromstring(index)
            profiles = {row.get("id"): row for row in selected.findall("Profile")}
            defaults = parent.find("Defaults")
            chosen = parent.findall("Profile")
            require(defaults is not None and len(chosen) == 2 and
                    all(row.get("id") in profiles and row.get("id") == defaults.get(row.get("sex"))
                        for row in chosen), "Invalid family defaults in template")
            selected[:] = [defaults, *(profiles[row.get("id")] for row in chosen)]
            index = matrix_parts.interchange(selected)
        expanded, parts = matrix_parts.resolve(index, inputs.__getitem__, expand=True)
        require(matrix_parts.interchange(parent) == matrix_parts.interchange(expanded),
                f"Matrix differs from template: {path.name}")
        path.write_bytes(index)
        edits.add(path.relative_to(stage).as_posix())
        directory = path.parent / "matrices"
        directory.mkdir()
        directories.add(directory.relative_to(stage).as_posix())
        for name, data in parts.items():
            target = path.parent / name
            member = target.relative_to(stage).as_posix()
            target.write_bytes(data)
            additions.add(member)
            if path == coat:
                item = ET.Element("file", source=member, destination=folder + "/" + name)
                extra_files.append(b"    " + ET.tostring(item, encoding="utf-8") + b"\n")
    module.write_bytes(config.replace(marker, b"".join(extra_files) + marker))
    return edits, additions, directories


def matched_version(version):
    return version.startswith("0.15.0") and "-dev." not in version

def build(spec, output, expected=None):
    require(spec["schemaVersion"] in (1, 2) and spec["templateVersion"] == "0.13.0", "Unsupported parent release")
    require(("matrixSha256" in spec) == (spec["schemaVersion"] == 2), "Wrong matrix manifest schema")
    require(CORE_VERSION.fullmatch(spec["version"]), "Supply an explicit supported SE core version")
    require(bool(re.fullmatch(r"[0-9a-f]{40}", spec["sourceSplitCommit"])), "Record the exact split source commit SHA")
    output = output.resolve()
    require(output.suffix.casefold() == ".7z" and not output.exists(), "Use a fresh output .7z")
    template, tool = (pinned(spec[key]) for key in ("template", "sevenZip"))
    kind = pinned(spec["splitReceipt"])
    split = read(kind)
    require(split["baselineArchiveSha256"] == spec["template"]["sha256"], "Split consumed a different base template")
    replacements = changed_geometry(kind.parent, split)
    for name, key in ((NATIVE, "runtime"), (READER, "stockFsmpReader")):
        replacements[name], _ = native_image(name, spec[key])
    require(spec["runtime"]["image"]["sha256"] != spec["stockFsmpReader"]["image"]["sha256"],
            "Runtime and stock reader must be distinct")
    preview = spec["version"] == "0.14.0-dev"
    text_key = "readmePrefix" if preview else "readme"
    instructions = pinned(spec[text_key]).read_bytes()
    damped = spec["version"].startswith("0.15.")
    minor = 15 if damped else 14
    metadata = {} if preview else check_rc_binaries(replacements[NATIVE], replacements[READER], core_minor=minor)
    with TemporaryDirectory(dir=output.parent) as td:
        stage, checked, reference = (Path(td) / name for name in ("stage", "checked", "reference"))
        names = archive_inventory(tool, template)
        seven(tool, "t", "-bd", template)
        seven(tool, "x", "-y", "-bd", f"-o{stage}", template)
        original, original_names = tree(stage)
        require(names == original_names, "Base archive listing and filesystem inventory differ")
        require(set(replacements) <= original.keys() and len(replacements) == 9, "Wrong exact replacement closure")
        for member, artifact in replacements.items():
            (stage / member).write_bytes(artifact.read_bytes())
        info = stage / "fomod/info.xml"
        version = ("<Version>" + spec["templateVersion"] + "</Version>").encode()
        info_bytes = info.read_bytes()
        require(info_bytes.count(version) == 1, "Template FOMOD version differs")
        info.write_bytes(info_bytes.replace(version, ("<Version>" + spec["version"] + "</Version>").encode()))
        require(ET.parse(info).findtext("Version") == spec["version"], "Rebuilt FOMOD metadata differs")
        edits = set(replacements) | {"fomod/info.xml", "README.md"}
        additions = set()
        if preview:
            readme = stage / "README.md"
            readme.write_bytes(instructions + readme.read_bytes())
        else:
            additions = release_text(stage, spec["version"], instructions)
            edits.add("fomod/ModuleConfig.xml")
        directories = set()
        if spec["schemaVersion"] == 2:
            matrix_edits, fragments, directories = stage_matrices(stage, spec["matrixSha256"])
            edits.update(matrix_edits)
            additions.update(fragments)
        removed = se_installer(stage, matched=matched_version(spec["version"]))
        if damped:
            edits.update(damp_motion(stage))
            if matched_version(spec["version"]):
                for path in stage.rglob("*.pex"):
                    public_script(path)
                    edits.add(path.relative_to(stage).as_posix())
        edits.add("fomod/ModuleConfig.xml")
        edits -= removed
        expected_tree, stage_names = tree(stage)
        changed = {member: values for member, values in expected_tree.items() if original.get(member) != values}
        require((original_names - {p.casefold() for p in removed}) | {p.casefold() for p in additions | directories} == stage_names
                and (original.keys() - removed) | additions == expected_tree.keys() and changed.keys() == edits | additions,
                "Unreviewed path or payload difference")
        route_table = check_installer(stage, expected_tree, changed)
        if not preview:
            check_reader_routes(route_table, expected_tree, core_minor=minor)
        if expected is not None:
            known = pinned(expected["image"])
            report = read(pinned(expected["manifest"]))
            require(report["sha256"] == expected["image"]["sha256"] and report["changedMembers"] == changed,
                    "Declared reference archive or changed members differ")
            require(archive_inventory(tool, known) == stage_names, "Reference member names differ")
            seven(tool, "x", "-y", "-bd", f"-o{reference}", known)
            require(tree(reference) == (expected_tree, stage_names), "Rebuilt installed files differ from reference")
        staged_archive = Path(td) / "core.7z"
        verify_archive(tool, stage, staged_archive, checked, expected_tree, stage_names)
        staged_archive.rename(output)
    return {"archive": str(output), **content(output), "template": spec["template"],
            "native": spec["runtime"], "reader": spec["stockFsmpReader"], "splitReceipt": spec["splitReceipt"],
            text_key: spec[text_key], "sevenZip": spec["sevenZip"],
            **({"matrixSha256": spec["matrixSha256"]} if spec["schemaVersion"] == 2 else {}),
            **({"skseMetadata": metadata, "members": expected_tree} if not preview else {}),
            "sourceSplitCommit": spec["sourceSplitCommit"], "version": spec["version"], "memberCount": len(expected_tree),
            "edition": "se", "removedMembers": sorted(removed & original.keys()), "changedMembers": changed,
            "motionRoutes": route_table, "exactReferenceMemberParity": expected is not None,
            "gameQualified": False}

def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--expected", type=Path)
    args = parser.parse_args()
    receipt = args.out.with_suffix(".json")
    require(not receipt.exists(), "Use a fresh receipt path next to the archive")
    result = build(read(args.inputs), args.out, read(args.expected) if args.expected else None)
    write(receipt, result)
    print(json.dumps({key: result[key] for key in ("archive", "sha256", "memberCount", "exactReferenceMemberParity")}))

if __name__ == "__main__":
    main()
