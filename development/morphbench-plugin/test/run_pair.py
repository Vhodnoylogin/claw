"""Exercise the packaged editor and two real asset pairs on a disposable Morphbench host."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parents[1]
VR_PROFILE = CHECKOUT / "claw vr/resources/current-014-chest.json"
PLUGIN_ID = "claw-human-link-dev-001"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def wolf_asset(wolf, relative):
    """Resolve an SE route under the same installation as the ordinary TRI."""
    path = Path(relative)
    if path.parent.as_posix() == "Meshes/Actors/WerewolfBeast/CLAW/Gravity":
        return wolf.parent / "CLAW/Gravity" / path.name
    return wolf / path.name


def check_observation(reference, capture):
    if any(capture[k] != reference[k] for k in ("sex", "enabled", "zero", "skeleton", "files")) or (
            capture.get("supportFiles", {}) != reference.get("supportFiles", {})):
        raise ValueError("Game and preview use different models or physics options")
    expected = "missing-provider" if reference.get("fallback") else "solver" if reference["enabled"] else "static"
    if capture["evidence"]["route"] != expected:
        raise ValueError("Game used a different provider route")


def stage_assets(human, wolf, output, references=None):
    pins = json.loads(VR_PROFILE.read_bytes())["inputSha256"]
    inputs = {}
    for family, sex in (("HIMBO-5.8", "male"), ("3BA-2.48", "female")):
        if references:
            ref = json.loads(references[sex].read_bytes())
            if ref["sex"] != sex:
                raise ValueError("Gravity reference has the wrong sex")
            paths = {Path(k).name: k for k in ref["files"]}
            if len(paths) != len(ref["files"]):
                raise ValueError("Ambiguous asset paths in gravity reference")
            pins = {name: ref["files"][k] for name, k in paths.items()}
        for name in (sex + "body_1.nif", sex + "body.tri"):
            relative = Path(family) / sex / name
            inputs[Path("human") / relative] = human / relative
        for name in (sex + "bodywerewolf_0.nif", sex + "bodywerewolf.tri"):
            source = wolf_asset(wolf, paths[name]) if references else wolf / name
            if digest(source) != pins[name]:
                raise ValueError(f"Wrong model or TRI for {name}")
            inputs[Path("wolf/CLAW-0140") / sex / name] = source

    staged = {}
    for path, source in inputs.items():
        dest = output / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        staged[path.as_posix()] = digest(dest)
    return staged


def stage_plugin(build, out):
    report = json.loads((build / "build-report.json").read_bytes())
    package = build / (PLUGIN_ID + ".zip")
    if digest(package) != report["sha256"]:
        raise ValueError("Add-on does not match its build report")
    with ZipFile(package) as archive:
        if (sorted(archive.namelist()) != report["files"] or
                any(Path(name).name != name for name in archive.namelist())):
            raise ValueError("Unexpected add-on package layout")
        catalog = (build / "catalog.json").read_bytes().strip()
        if archive.read("catalog.js") != b'"use strict";\nwindow.CLAWMorphCatalog = ' + catalog + b";\n":
            raise ValueError("Native comparison catalog differs from the packaged one")
        archive.extractall(out / "plugins/claw-comparison")
    shutil.copyfile(build / "catalog.json", out / "catalog.json")
    return report["sha256"]


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("host", "vendor", "build", "human", "wolf", "native", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--expect", choices=("batch", "legacy"), required=True)
    parser.add_argument("--gravity", type=Path, nargs=2, metavar=("MALE_JSON", "FEMALE_JSON"),
                        help="Use the SE installation bound to these two check-se-gravity reports")
    parser.add_argument("--observed", type=Path, nargs=2, metavar=("MALE_JSON", "FEMALE_JSON"),
                        help="Replay the inputs and sampled vertices from two gravity_readback reports")
    args = parser.parse_args()
    if args.observed and not args.gravity:
        parser.error("--observed requires --gravity")
    out = args.out.resolve()
    if out.is_relative_to(CHECKOUT) and not out.is_relative_to(CHECKOUT / "morphbench-plugin/target"):
        parser.error("Use a fresh external directory or a directory in morphbench-plugin/target")
    out.mkdir(parents=True)
    package_hash = stage_plugin(args.build, out)
    resources = out / "resources"
    references = dict(zip(("male", "female"), args.gravity)) if args.gravity else None
    inputs = stage_assets(args.human, args.wolf, resources, references)
    for sex, source in (references or {}).items():
        shutil.copyfile(source, out / (sex + "-reference.json"))
    for sex, source in zip(("male", "female"), args.observed or ()):
        capture = json.loads(source.read_bytes())
        if capture["sex"] != sex or not capture["preview"]["availability"]:
            raise ValueError("Expected a matching measured player with explicit trait availability")
        check_observation(json.loads(references[sex].read_bytes()), capture)
        for name, sha in capture["files"].items():
            if name.lower().endswith((".nif", ".tri")) and digest(wolf_asset(args.wolf, name)) != sha:
                raise ValueError("Observed NIF or TRI differs from the installed model")
        shutil.copyfile(source, out / (sex + "-observed.json"))
        (out / (sex + "-preview.json")).write_text(
            json.dumps(capture["preview"], allow_nan=False), encoding="utf-8")
    tree = {file.relative_to(args.host).as_posix(): digest(file)
            for file in args.host.rglob("*") if file.is_file() and "__pycache__" not in file.parts}
    tree_hash = sha256(json.dumps(tree, sort_keys=True).encode()).hexdigest()

    os.environ["MORPHBENCH_LANG"] = "en"
    sys.path[:0] = [str(args.host.resolve()), str(args.vendor.resolve())]
    from morphbench import MorphBench
    from morphbench.config import Config
    from morphbench.i18n import use
    from morphbench.journal import Journal
    from presenters.serve import WebServer

    use("en")
    cfg = Config(out / "settings.json")
    for key, value in {"language": "en", "pynifly": str(args.vendor.resolve() / "io_scene_nifly"),
                       "addonDirectory": str(out / "plugins"), "addonExportMaxBytes": 32 * 1024 * 1024,
                       "logFile": str(out / "preview.log")}.items():
        cfg.set(key, value)
    bench = MorphBench(cfg)
    bench.addon_enable(PLUGIN_ID, True)
    server = WebServer(bench, root=resources, host="127.0.0.1", port=0, with_morphs=False, journal=Journal())
    server.start()
    try:
        ready = {"url": server.url, "hostTreeSha256": tree_hash, "packageSha256": package_hash, "inputs": inputs,
                 "gravity": {sex: digest(out / (sex + "-reference.json")) for sex in (references or {})},
                 "observed": bool(args.observed)}
        (out / "READY.json").write_text(json.dumps(ready, indent=2), encoding="utf-8")
        subprocess.run(["node", HERE / "paired-browser.cjs", out, args.expect], check=True, timeout=150)
    finally:
        server.stop()
    for path, original in inputs.items():
        if digest(resources / path) != original:
            raise ValueError(f"Preview changed its input: {path}")
    subprocess.run(["node", HERE / "verify-native.cjs", out, args.native.resolve()], check=True, timeout=30)
    print(f"Verified HIMBO and 3BA export, reimport and native replay in {out}")


if __name__ == "__main__":
    run()
