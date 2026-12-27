"""Prepare the ignored inputs of a trusted local test checkout and run the offline suite."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TARGET = HERE.parents[1] / "claw/target"


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked(path, expected):
    if digest(path) != expected:
        raise ValueError(f"Input digest mismatch: {path}")
    return path


def stage(source, files):
    # Tests read relative to their own checkout. Only fill missing files.
    plan = []
    for name, expected in files.items():
        rel = Path(name)
        if not rel.parts or rel.anchor or ".." in rel.parts or rel.parts[0] not in ("bodies", "references", "test-assets"):
            raise ValueError(f"Unexpected test file: {name}")
        dest = TARGET / rel
        if dest.resolve() != dest or not dest.is_relative_to(TARGET):
            raise ValueError(f"Unexpected target: {dest}")
        if dest.exists():
            checked(dest, expected)
        else:
            plan.append((checked(source / rel, expected), dest, expected))
    for src, dest, expected in plan:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with src.open("rb") as inp, dest.open("xb") as out:
            shutil.copyfileobj(inp, out)
        checked(dest, expected)


def run(a):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(a.adapter),
               CLAW_AUTOTEST_SOURCE=str(a.adapter), CLAW_PRESET_TOOL=str(a.preset),
               CLAW_MATRIX_CAPTURE_CLI=str(a.preset), CLAW_MATRIX_CAPTURE_CLI_SHA256=digest(a.preset),
               CLAW_FSMP_MASS_READBACK_REQUIRED="1")
    for file, entry in read(a.adapter / "test-sources.json").items():
        checked(a.adapter / "skyrim_autotest" / file, entry["sha256"])
    data = a.kit / "fixtures"
    inventory = read(a.kit / "provenance.json")["sha256ByPath"]
    replays = {}
    for file, entry in inventory.items():
        if file.startswith("fixtures/replay/"):
            key = Path(file).stem
            if key in replays or not re.fullmatch(r"CLAW_(?:FSMP|MIXED_SOURCE)_[A-Z0-9_]+_(?:XML|EVIDENCE)", key):
                raise ValueError(f"Unexpected replay input: {file}")
            replays[key] = str(checked(a.kit / file, entry["sha256"]))
    if not replays:
        raise ValueError("No physics replay inputs")
    env.update(replays)
    receipt = checked(data / "receipt.json", inventory["fixtures/receipt.json"]["sha256"])
    # Keep the source receipt intact. Its archival path fields are never opened.
    pins = read(receipt)["inputs"][:6]
    files = (data / "playeronly-fixture.zip", data / "baseline-fixture.zip", a.elegant,
             data / "CLAWDistribution-090.dll", a.pynifly / "NiflyDLL.dll", a.pynifly / "pyn/pynifly.py")
    for file, pin in zip(files, pins, strict=True):
        checked(file, pin["sha256"])
    for key, file in zip(("PACKAGE", "BASELINE", "ELEGANT_ARCHIVE", "NATIVE_DLL", "PYNIFLY", "SEVENZIP"),
                         (*files[:4], a.pynifly, a.seven_zip), strict=True):
        env["CLAW_PLAYERONLY_" + key] = str(file)
    stage(a.assets, read(a.kit / "test-assets.json"))
    return subprocess.call([sys.executable, "-B", HERE / "build.py", "test-integration"], env=env)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("kit", "assets", "adapter", "preset", "elegant", "pynifly", "seven-zip"):
        parser.add_argument("--" + arg, type=lambda s: Path(s).resolve(strict=True), required=True)
    raise SystemExit(run(parser.parse_args()))
