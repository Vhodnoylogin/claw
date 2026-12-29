"""Build a separate, private VR contact overlay. Never install CBPC or touch a profile."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import zipfile

DEV = Path(__file__).resolve().parents[3]
PHYSICS = DEV / "claw/src/python/physics"
VR = DEV / "claw vr"
sys.path.insert(0, str(PHYSICS))
import build as host
import wiring
from package_vr import check_player_assets, pack, vr

QUEST = DEV / "tools/contact-host/CLAWPhysicsHostQuest.yaml"
CONFIGS = ("SKSE/Plugins/CBPCMasterConfig_CLAWVRContacts.txt", "SKSE/Plugins/CBPConfig_CLAWVRContacts.txt")
SKELETON = "Meshes/Actors/WerewolfBeast/Character Assets/skeleton.nif"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def data_source(layout):
    source = VR / "resources/contact-support.json"
    recipe = json.loads(source.read_bytes())
    if layout["source"] != digest(source):
        raise ValueError("Changed VR support since generation")
    key = {name: layout[name] for name in ("schema", "coordinates", "source", "skeleton", "nodes")}
    if "CLAW.VR." + hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest() != layout["identity"]:
        raise ValueError("Layout identity mismatch")
    world = recipe["profiles"]
    slots = []
    for index, (male, female) in enumerate(zip(world["world-male"]["slots"], world["world-female"]["slots"], strict=True)):
        # Only the default full NPC map can be described statically. The alias
        # helper requires the exact native map before any VR mutation.
        node = layout["nodes"]["Nose" if index == 20 else female[0]]
        slots.append(dict(node=node, female=True, male=True if male else None,
                          sexMask="both" if male else "female"))
    model = dict(schemaVersion=3, modelIdentity=layout["identity"], morphs=recipe["morphs"], slots=slots)
    return host.render_data({"indexBase": 0x434C0000}, {}, model)


def run(directory, log, *command):
    with log.open("wb") as output:
        result = subprocess.run(list(map(str, command)), cwd=directory, stdout=output,
                                stderr=subprocess.STDOUT, timeout=120)
    if result.returncode:
        raise RuntimeError(f"{command[0]} exited with {result.returncode}, see {log}")


def compile_host(out, layout, caprica, flags, imports, spriggit=None, cached_host=None):
    data = out / "Data"
    src = out / "source"
    scripts = data / "Scripts"
    src.mkdir(parents=True)
    scripts.mkdir(parents=True)
    for source in (PHYSICS / "papyrus").glob("CLAWPhysics*.psc"):
        shutil.copyfile(source, src / source.name)
    (src / "CLAWPhysicsData.psc").write_text(data_source(layout), encoding="ascii")
    sources = sorted(src.glob("*.psc"))
    run(src, out / "caprica.log", caprica, "--game", "skyrim", "--async-read", "0", "--async-write", "0",
        "--allow-unknown-events", "1", "--flags", flags, "--output", scripts, "--import", imports,
        *(path.name for path in sources))
    if {path.stem for path in scripts.glob("*.pex")} != {path.stem for path in sources}:
        raise ValueError("Incomplete Papyrus output")
    for path in scripts.glob("*.pex"):
        pack.public_script(path)
    recipe = wiring.recipe()
    records = out / "plugin-source"
    wiring.write_sources(records, recipe)
    quest, = (records / "Quests").glob("*.yaml")
    shutil.copyfile(QUEST, quest)
    plugin = data / wiring.PLUGIN
    if cached_host is None:
        run(out, out / "spriggit.log", spriggit, "deserialize", "--InputPath", records, "--OutputPath", plugin)
    else:
        # Fully compare the input records and check the emitted binary independently.
        for record in records.rglob("*"):
            if record.is_file():
                cached = cached_host / "plugin-source" / record.relative_to(records)
                if json.loads(record.read_bytes()) != json.loads(cached.read_bytes()):
                    raise ValueError("Cached host source differs: " + record.name)
        original = cached_host / "package" / wiring.PLUGIN
        if digest(original) != "8575f01a7ddc1a4b544b27e0b28cabdd460c6b0585d208df84fffd0a80b335ea":
            raise ValueError("Unknown quest binary in host cache")
        shutil.copyfile(original, plugin)
    checked = wiring.validate_plugin(plugin, recipe, ordinary=True)
    (data / "SEQ").mkdir()
    (data / "SEQ" / (plugin.stem + ".seq")).write_bytes(struct.pack("<I", checked["questForm"]))


def package(plan, dll, out, **tools):
    out = host.destination(out)
    layout = json.loads((plan / "layout.json").read_bytes())
    binary = dll.read_bytes()
    markers = (layout["identity"].encode(), b"GetContactNodes", b"BeginContactTransfer", b"AdvanceContacts",
               b"ContactRigAbsent", b"BeginLoadedPlayerWorld", b"AttachColliderSphere", b"AttachColliderCapsule", b"DetachCollider")
    if binary[:2] != b"MZ" or not all(marker in binary for marker in markers):
        raise ValueError("Expected a VR contact build of CLAWDistribution for this layout")
    check_player_assets(binary, vr.MOTION_CORE)
    for name in (*CONFIGS, SKELETON):
        if digest(plan / "Data" / name) != layout["files"][name]["sha256"]:
            raise ValueError("Changed receiver asset " + name)
    compile_host(out, layout, **tools)
    data = out / "Data"
    (data / "Docs").mkdir()
    shutil.copyfile(VR / "resources/CLAW-VR-Contacts.txt", data / "Docs/CLAW-VR-Contacts.txt")
    for name in (*CONFIGS, SKELETON):
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(plan / "Data" / name, data / name)
    (data / "SKSE/Plugins/CLAWDistribution.dll").write_bytes(binary)
    receipt = dict(identity=layout["identity"], edition="vr", diagnostics=b"CLAW posed VR ACK " in binary, files={})
    with zipfile.ZipFile(out / "CLAW-VR-Contacts.zip", "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(data.rglob("*")):
            if path.is_file():
                name = path.relative_to(data).as_posix()
                archive.write(path, name)
                receipt["files"][name] = digest(path)
    (out / "manifest.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("plan", "dll", "out", "caprica", "flags", "imports"):
        cli.add_argument("--" + key, type=Path, required=True)
    quest = cli.add_mutually_exclusive_group(required=True)
    quest.add_argument("--spriggit", type=Path)
    quest.add_argument("--cached-host", type=Path)
    package(**{key: value.resolve() for key, value in vars(cli.parse_args()).items() if value is not None})
