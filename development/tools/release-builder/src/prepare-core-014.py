"""Verify a CLAW 0.14 preview or a local native release build before packaging."""
import argparse
import importlib.util
import json
import ntpath
from pathlib import Path, PureWindowsPath
import re

ROOT = Path(__file__).resolve().parents[3] / "claw"
COMMON = ROOT.parent / "common part/src"
CPP = ROOT / "src/cpp"
RUNTIME_LIST = CPP / "runtime-sources.txt"
RUNTIME_SOURCES = [CPP / name for name in RUNTIME_LIST.read_text().splitlines()]
PREFIX = Path(__file__).resolve().parents[1] / "resources/PREVIEW-HEADER.md"
SPLIT_COMMIT = "af02c9e78e81eb16f25b9c055592aead3eb60b49"
PINS = {
    "template": "ef290461db221792e0bb7a31de8d91b9feda4de146bafb4f86ef9f38a480a03e",
    "sevenZip": "e2ca3ec168ae9c0b4115cd4fe220145ea9b2dc4b6fc79d765e91f415b34d00de",
    "splitReceipt": "6ecbcb1554d69102b5d856943a5b7eaa0f5e7e2f7dbc8193401ad5093506dec8",
    "readmePrefix": "25e217171beef97d97d9b8a615d9cfac827dca0f20971164d2a79d28db395f49",
    "readme": "0cf7a3795fe73efdabe8af53d1a43065b37697f3e049da1646868a14f76742f1",
}

_module = importlib.util.spec_from_file_location("core014", Path(__file__).with_name("package-core-014.py"))
core = importlib.util.module_from_spec(_module)
_module.loader.exec_module(core)


def external(path):
    core.require(path.is_absolute(), f"Supply an absolute path: {path}")
    resolved = path.resolve()
    core.require(not resolved.is_relative_to(ROOT.parent), "Use external build paths outside the checkout")
    return resolved


def verified(key, path):
    spec = {"path": str(path), "sha256": PINS[key]}
    core.pinned(spec)
    return spec


def source_hashes():
    """Recreate the relative CMake source inventory without looking up any old checkout."""
    files = [ROOT / "CMakeLists.txt", CPP / "build.ps1", CPP / "CMakeLists.txt",
             COMMON / "CMakeLists.txt", COMMON / "MatrixKernel.cpp", COMMON / "Projection.inl", COMMON / "SourceBinding.inl",
             CPP / "src/Preset.cpp", RUNTIME_LIST, *RUNTIME_SOURCES]
    files.extend(p for folder in (CPP / "include", COMMON.parent / "include") for p in folder.rglob("*")
                 if p.suffix in {".h", ".hpp", ".inl"} and p.is_file())
    return {p.relative_to(ROOT.parent).as_posix(): core.content(p)["sha256"] for p in files}


def check_runtime(record):
    sources = record.get("sourceSha256")
    tools = record.get("toolAndLibrarySha256")
    core.require(isinstance(sources, dict) and sources and isinstance(tools, dict) and tools,
                 "Supply the CMake runtime build inventory")
    # BUILD.json records Windows paths. Only the verified relative paths are portable.
    prefix = PureWindowsPath(ntpath.commonpath(list(sources)))
    relative = {PureWindowsPath(p).relative_to(prefix).as_posix(): digest for p, digest in sources.items()}
    core.require(len(relative) == len(sources) and relative == source_hashes(), "CMake source inventory differs")
    required = {"cl.exe", "link.exe", "cmake.exe", "IPluginInterface.h", "stock-vr-physics-model.h"}
    core.require(required <= {PureWindowsPath(p).name for p in tools} and
                 all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in tools.values()),
                 "Incomplete runtime tool and library inventory")


def check_reader(record):
    for key, filename in (("recipeSha256", "BUILD-RECIPE.json"), ("bulletClosureSha256", "BULLET-HEADERS.json")):
        core.require(record.get(key) == core.content(CPP / "stock-fsmp" / filename)["sha256"],
                     f"Reader receipt differs from {filename}")


def se_runtime(folder, receipt):
    """Bind a local Release DLL to the actual CMake/MSBuild inputs without a VR model."""
    folder = external(folder)
    cache = folder / "CMakeCache.txt"
    values = dict(re.findall(r"^(\w+):\w+=(.*)$", cache.read_text(encoding="utf-8"), re.M))
    core.require(values.get("CLAW_RUNTIME") == values.get("CLAW_CONFIGURED_RUNTIME") == "SE"
                 and Path(values["CLAWDistribution_SOURCE_DIR"]) == CPP, "Expected this checkout's SE build")
    build = Path(values["CLAWDistribution_BINARY_DIR"])
    core.require(build.is_relative_to(folder), "Unrelated SE build tree")
    image = build / "Release/CLAWDistribution.dll"
    core.x64_dll(image)
    logs = [cache]
    objects = set()
    sources = set()
    for target, units in (
            ("claw-preset-core", {CPP / "src/Preset.cpp", COMMON / "MatrixKernel.cpp"}),
            ("CLAWDistribution", {p for p in RUNTIME_SOURCES if p.suffix == ".cpp" and p.name != "VRPlayerRig.cpp"})):
        trace = build / (target + ".dir") / "Release" / (target + ".tlog")
        items, commands, reads = [trace / name for name in ("Cl.items.tlog", "CL.command.1.tlog", "CL.read.1.tlog")]
        logs.extend((items, commands, reads))
        compiled = {Path(src): Path(obj) for src, obj in
                    (line.split(";") for line in items.read_text(encoding="utf-8-sig").splitlines())}
        core.require({p for p in compiled if p.name != "cmake_pch.cxx"} == units
                     and all(src.stat().st_mtime_ns <= obj.stat().st_mtime_ns <= image.stat().st_mtime_ns
                             for src, obj in compiled.items()), "Stale or missing SE compilation unit")
        sources.update(units)
        sources.update(p for line in reads.read_text(encoding="utf-16").splitlines()
                       if not line.startswith("^") and (p := Path(line)).is_relative_to(ROOT.parent))
        if target == "CLAWDistribution":
            objects.update(compiled.values())
            options = [s for s in commands.read_text(encoding="utf-16").splitlines() if s.startswith("/c ")]
            core.require(options and all("CLAW_RUNTIME_SE=1" in s and "CLAW_PHYSICS_MODEL_HEADER" not in s
                                         for s in options), "Non-SE compilation options")
    link, output = trace / "link.read.1.tlog", trace / "link.write.1.tlog"
    logs.extend((link, output))
    linked = {Path(s) for s in link.read_text(encoding="utf-16").splitlines() if not s.startswith("^")}
    core.require({p for p in linked if p.suffix.lower() == ".obj"} == objects
                 and image in map(Path, output.read_text(encoding="utf-16").splitlines())
                 and build / "Release/claw-preset-core.lib" in linked, "Wrong SE linker inputs")
    core.require(all(p.stat().st_mtime_ns <= image.stat().st_mtime_ns for p in sources), "Rebuild changed SE sources")
    tools = {p for p in linked if p.suffix.lower() == ".lib"}
    tools.update(Path(values[k]) for k in ("CLAW_OBODY_HEADER", "CLAW_SKEE_HEADER", "CMAKE_COMMAND"))
    def inventory(paths):
        return {str(p): core.content(p)["sha256"] for p in sorted(paths)}
    data = dict(core.content(image), runtime="SE", sourceSha256=inventory(sources),
                toolAndLibrarySha256=inventory(tools), buildLogs=inventory(logs))
    with receipt.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2)
    return {"image": {"path": str(image), "sha256": data["sha256"]},
            "compileReceipt": {"path": str(receipt), "sha256": core.content(receipt)["sha256"]}}


def check_direct_runtime(record, folder):
    """The direct MSVC build snapshots a copy of cpp, plus external dependencies."""
    sources = record.get("sourceSha256", {})
    tools = record.get("toolAndLibrarySha256", {})
    required = {"cl.exe", "link.exe", "IPluginInterface.h", "CommonLibSSE.lib"}
    core.require(required <= {Path(p).name for p in tools}, "Incomplete MSVC build inventory")
    for inventory in (tools, sources):
        for path, digest in inventory.items():
            core.pinned({"path": path, "sha256": digest})
    model = record.get("generatedPhysicsModelHeader")
    core.require(model and sources.get(model["path"]) == model["sha256"], "Missing physics model in build")
    # A matching file hash alone does not show that the compiler saw that unit.
    # All MSVC reports must point at the same source snapshot.
    units = {}
    for unit in RUNTIME_SOURCES:
        if unit.suffix != ".cpp":
            continue
        report = folder / f"{unit.stem}-dependencies.json"
        core.require(report.is_file(), f"Release compilation omitted {unit.name}")
        units[unit.name] = core.read(report)["Data"]
    core.require({"Plugin.cpp", "VRPlayerRig.cpp", "PhysicsRuntime.cpp"} <= units.keys(),
                 "Missing runtime entry, rig or physics unit")
    root = Path(units["Plugin.cpp"]["Source"]).parent.parent
    for name, inputs in units.items():
        core.require(Path(inputs["Source"]) == root / "src" / name,
                     f"Release compilation used a different source for {name}")
    core.require(Path(model["path"]) in {Path(p) for p in units["PhysicsRuntime.cpp"]["Includes"]},
                 "Release compilation omitted the physics model")
    built = {Path(p).relative_to(root).as_posix(): digest for p, digest in sources.items()
             if Path(p).is_relative_to(root)}
    common = root.parents[2] / "common part"
    built.update({"common part/" + Path(p).relative_to(common).as_posix(): digest
                  for p, digest in sources.items() if Path(p).is_relative_to(common)})
    current = {p.removeprefix("claw/src/cpp/"): h
               for p, h in source_hashes().items()
               if Path(p).suffix in {".cpp", ".h", ".hpp", ".inl"}}
    # MSVC may have lowercased the directory name in its dependency log.
    core.require(built == current, "MSVC source inventory differs from this checkout")


def check_reader_sources(folder):
    """Compare the reader's actual source tree to this checkout, including route pins."""
    inputs = core.read(folder / "compiler-dependencies.json")["Data"]
    source = Path(inputs["Source"]).parent.parent
    for name in ("stock-fsmp/Plugin.cpp", "stock-fsmp/FsmpOwnership.h", "stock-fsmp/RoutePins.inc",
                 "stock-fsmp/upstream/PluginAPI.h", "src/StockFsmpWriteAdmission.cpp",
                 "include/claw/StockFsmpWriteAdmission.h", "include/claw/RuntimeSupport.h"):
        core.require(core.content(source / name) == core.content(CPP / name),
                     f"Reader source differs from this checkout: {name}")


def native_pair(member, image, receipt, *, release=False):
    def pin(path):
        path = external(path)
        return {"path": str(path), "sha256": core.content(path)["sha256"]}

    pair = {"image": pin(image), "compileReceipt": pin(receipt)}
    _, record = core.native_image(member, pair)
    if member == core.NATIVE:
        if release:
            check_direct_runtime(record, receipt.parent)
        else:
            check_runtime(record)
    else:
        check_reader(record)
        if release:
            check_reader_sources(receipt.parent)
    return pair


def prepare(args):
    out = external(args.out)
    core.require(out.suffix.lower() == ".json" and not out.exists(), "Use a fresh external .json output")
    version = getattr(args, "version", "0.14.0-dev")
    core.require(core.CORE_VERSION.fullmatch(version), "Invalid CLAW SE version")
    release = version != "0.14.0-dev"
    spec = {
        "schemaVersion": 2, "version": version, "templateVersion": "0.13.0",
        "matrixSha256": core.matrix_hashes(core.matrix_inputs()),
        "sourceSplitCommit": SPLIT_COMMIT,
        "template": verified("template", external(args.template)),
        "sevenZip": verified("sevenZip", external(args.seven_zip)),
        "splitReceipt": verified("splitReceipt", external(args.split_receipt)),
    }
    if release:
        spec["readme"] = verified("readme", core.RC_README)
    else:
        spec["readmePrefix"] = verified("readmePrefix", PREFIX)
    split = Path(spec["splitReceipt"]["path"])
    report = core.read(split)
    core.require(report["baselineArchiveSha256"] == PINS["template"], "Wrong chest split baseline")
    core.changed_geometry(split.parent, report)
    spec["stockFsmpReader"] = native_pair(core.READER, args.reader, args.reader_receipt, release=release)
    if getattr(args, "se_build", None):
        core.require(release and not args.runtime and not args.runtime_receipt, "Use --se-build alone for an SE release")
        spec["runtime"] = se_runtime(args.se_build, out.with_suffix(".native.json"))
    else:
        core.require(args.runtime and args.runtime_receipt, "Supply --se-build or a runtime and its receipt")
        spec["runtime"] = native_pair(core.NATIVE, args.runtime, args.runtime_receipt, release=release)
    core.require(spec["runtime"]["image"]["sha256"] != spec["stockFsmpReader"]["image"]["sha256"],
                 "Runtime and stock reader must be distinct")
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(spec, stream, indent=2)
        stream.write("\n")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="0.14.0-dev",
                        help="0.15.0-dev.N or 0.15.0-rcN for the SE build, 0.14.0-dev for the historical preview")
    for name in ("se-build", "runtime", "runtime-receipt"):
        parser.add_argument("--" + name, type=Path)
    for name in ("template", "seven-zip", "split-receipt", "reader", "reader-receipt", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        print(prepare(args))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
