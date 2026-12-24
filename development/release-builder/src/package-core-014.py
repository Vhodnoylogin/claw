"""Assemble one CLAW SE core archive from a pinned 0.13 template and 0.14 outputs."""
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
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

MAIN = Path(__file__).resolve().parents[2] / "claw"
CPP = MAIN / "src/cpp"
STOCK = CPP / "stock-fsmp"
RC_README = Path(__file__).resolve().parents[1] / "resources/RC-README.md"
NOTICE_FILES = ("FSMP-LICENSE", "FSMP-EXCEPTIONS", "Bullet-LICENSE")
MESH = "Meshes/Actors/WerewolfBeast/Character Assets"
NATIVE = "10 Native/SKSE/Plugins/CLAWDistribution.dll"
READER = "40 Motion/Stock FSMP support/SKSE/Plugins/CLAWStockFsmpMatrixReader.dll"
MOVEMENT = ("tailMotion", "abdomenMotion", "breastMotion")
NO_RUNTIME_SUFFIXES = {".dds", ".log", ".py", ".cpp", ".h", ".exe", ".obj", ".pdb", ".zip", ".7z"}
SOURCE_NIFS = {
    "female": ("00 Base", "40 Motion/Anatomy mesh", "40 Motion/FSMP Abdomen"),
    "male": ("00 Base", "40 Motion/FSMP Abdomen"),
}

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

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

def check_installer(folder, members, changed):
    module = ET.parse(folder / "fomod/ModuleConfig.xml")
    require(module.find("./moduleDependencies[@operator='And']/fileDependency[@file='RaceMenu.esp'][@state='Active']") is not None,
            "Missing RaceMenu hard gate")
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
        require(destinations.get(reader_dest) == (READER if any(value == "on" for value in selection[1:]) else None),
                f"Unexpected stock FSMP wrapper in route {selection}")
        if selection == ("off", "off", "off"):
            require(len(destinations) == len(aliases), "Static installation carries runtime physics files")
        routes[selection] = destinations
    require(set(routes) == set(product(("off", "on"), repeat=3)), "Expected all eight motion choices")
    return {"/".join(k): v for k, v in routes.items()}

def check_reader_routes(routes, members):
    """Join the installed XML and both NIF endpoints to the reader's compiled table."""
    table = (STOCK / "RoutePins.inc").read_text(encoding="utf-8")
    variants = {(x["male"], name): x for x in read(STOCK / "ROUTE-PINS.json") for name in x["variants"]}
    counts = 0
    for key, files in routes.items():
        switches = key.split("/")
        _, abdomen, breast = (int(v == "on") for v in switches)
        variant = "fsmp" + "".join("-" + flag.removesuffix("Motion") for flag, state in
                                    zip(MOVEMENT, switches, strict=True) if state == "on")
        for sex, mask, xml in (("female", 3 * abdomen + 12 * breast, "CLAWAnatomyFemale.xml"),
                               ("male", abdomen, "CLAWAbdomenTrial.xml")):
            if not mask:
                continue
            config = files[f"SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/{xml}"]
            endpoints = [files[f"{MESH}/{sex}PlayerWerewolf_{i}.nif"] for i in (0, 1)]
            hashes = [members[p]["sha256"] for p in [config, *endpoints]]
            route = variants[sex == "male", variant]
            require(mask == route["roleMask"] and hashes == [route[k] for k in ("xml", "nif0", "nif1")],
                    f"Unexpected motion data for {key} {sex}")
            entry = "RoutePin{" + ", ".join([str(sex == "male").lower(), str(mask),
                                              *(f'"{h}"' for h in hashes)]) + "}"
            require(table.count(entry) == 1, f"No matching FSMP reader route for {key} {sex}")
            counts += 1
    require(counts == 10, "Missing stock anatomy routes")

def check_rc_binaries(runtime, reader):
    """Read the real SKSE exports without loading either DLL."""
    metadata = run_path(str(Path(__file__).with_name("package-distribution.py")))["pe_metadata"]
    result = {}
    for path in (runtime, reader):
        record = metadata(path)
        require(record and record["pluginName"] == path.stem, f"Unexpected SKSE identity: {path.name}")
        result[path.stem] = record
    require(result[runtime.stem]["pluginVersionPacked"] == 14 << 16, "Expected CLAW 0.14.0 in SKSE metadata")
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


def build(spec, output, expected=None):
    require(spec["schemaVersion"] == 1 and spec["templateVersion"] == "0.13.0", "Unsupported parent release")
    require(bool(re.fullmatch(r"0\.14\.0(?:-dev|-rc\d+)?", spec["version"])), "Supply an explicit 0.14 core version")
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
    metadata = {} if preview else check_rc_binaries(replacements[NATIVE], replacements[READER])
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
        expected_tree, stage_names = tree(stage)
        changed = {member: values for member, values in expected_tree.items() if original.get(member) != values}
        require(original_names | {p.casefold() for p in additions} == stage_names
                and original.keys() | additions == expected_tree.keys() and changed.keys() == edits | additions,
                "Unreviewed path or payload difference")
        route_table = check_installer(stage, expected_tree, changed)
        if not preview:
            check_reader_routes(route_table, expected_tree)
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
            **({"skseMetadata": metadata, "members": expected_tree} if not preview else {}),
            "sourceSplitCommit": spec["sourceSplitCommit"], "version": spec["version"], "memberCount": len(expected_tree),
            "changedMembers": changed, "motionRoutes": route_table, "exactReferenceMemberParity": expected is not None,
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
