"""Prepare an external package-core input file for the reviewed 0.14 development preview."""
import argparse
import importlib.util
import json
import ntpath
from pathlib import Path, PureWindowsPath
import re

ROOT = Path(__file__).resolve().parents[4]
CPP = ROOT / "src/main/cpp"
PREFIX = ROOT / "src/main/resources/publication/preview-014/PREVIEW-HEADER.md"
SPLIT_COMMIT = "af02c9e78e81eb16f25b9c055592aead3eb60b49"
PINS = {
    "template": "ef290461db221792e0bb7a31de8d91b9feda4de146bafb4f86ef9f38a480a03e",
    "sevenZip": "e2ca3ec168ae9c0b4115cd4fe220145ea9b2dc4b6fc79d765e91f415b34d00de",
    "splitReceipt": "6ecbcb1554d69102b5d856943a5b7eaa0f5e7e2f7dbc8193401ad5093506dec8",
    "readmePrefix": "25e217171beef97d97d9b8a615d9cfac827dca0f20971164d2a79d28db395f49",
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
             CPP / "shared/CMakeLists.txt", CPP / "shared/MatrixKernel.cpp",
             CPP / "src/Plugin.cpp", CPP / "src/Preset.cpp"]
    files.extend(p for folder in ("include", "shared") for p in (CPP / folder).rglob("*")
                 if p.suffix in {".h", ".hpp", ".inl"} and p.is_file())
    return {p.relative_to(ROOT).as_posix(): core.content(p)["sha256"] for p in files}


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


def native_pair(member, image, receipt):
    def pin(path):
        path = external(path)
        return {"path": str(path), "sha256": core.content(path)["sha256"]}

    pair = {"image": pin(image), "compileReceipt": pin(receipt)}
    _, record = core.native_image(member, pair)
    if member == core.NATIVE:
        check_runtime(record)
    else:
        check_reader(record)
    return pair


def prepare(args):
    out = external(args.out)
    core.require(out.suffix.lower() == ".json" and not out.exists(), "Use a fresh external .json output")
    spec = {
        "schemaVersion": 1, "version": "0.14.0-dev", "templateVersion": "0.13.0",
        "sourceSplitCommit": SPLIT_COMMIT,
        "template": verified("template", external(args.template)),
        "sevenZip": verified("sevenZip", external(args.seven_zip)),
        "readmePrefix": verified("readmePrefix", PREFIX),
        "splitReceipt": verified("splitReceipt", external(args.split_receipt)),
    }
    split = Path(spec["splitReceipt"]["path"])
    report = core.read(split)
    core.require(report["baselineArchiveSha256"] == PINS["template"], "Wrong chest split baseline")
    core.changed_geometry(split.parent, report)
    spec["runtime"] = native_pair(core.NATIVE, args.runtime, args.runtime_receipt)
    spec["stockFsmpReader"] = native_pair(core.READER, args.reader, args.reader_receipt)
    core.require(spec["runtime"]["image"]["sha256"] != spec["stockFsmpReader"]["image"]["sha256"],
                 "Runtime and stock reader must be distinct")
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(spec, stream, indent=2)
        stream.write("\n")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("template", "seven-zip", "split-receipt", "runtime", "runtime-receipt",
                 "reader", "reader-receipt", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        print(prepare(args))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
