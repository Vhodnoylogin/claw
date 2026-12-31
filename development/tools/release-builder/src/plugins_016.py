"""Compile each CDD87 override and its own host quest into one Form 44 ESP."""
import argparse
import json
from pathlib import Path
from runpy import run_path
from shutil import copyfile
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from package_vr import vr, require, pack
from package_vr_contacts import QUEST, wiring, data_source, PHYSICS

OBODY = run_path(str(vr.ROOT / "src/papyrus/obody/build.py"))
CORE = "CLAW.esp"


def sources(name):
    meta = json.loads((vr.BASE / "spriggit-meta.json").read_bytes())
    meta["ModKey"] = name
    armor = (vr.BASE / "ArmorAddons" / vr.ARMATURE).read_text(encoding="utf-8-sig")
    header = (vr.BASE / "RecordData.yaml").read_text(encoding="utf-8-sig")
    if name == vr.ADDON:
        armor = vr.armor_source(armor, vr.SEXES)
        header = vr.addon_header(header)
        # All VMAD references (including the alias array) must refer to this ESP.
        quest = json.loads(QUEST.read_text(encoding="utf-8").replace("000800:" + wiring.PLUGIN, "000800:" + name))
    else:
        require(name == CORE, "Unknown target")
        quest, = (v for k, v in OBODY["records"](True).items() if k.startswith("Quests/"))
        quest["FormKey"] = "000800:" + name
    return {"RecordData.yaml": header, "spriggit-meta.json": json.dumps(meta, indent=2),
            "ArmorAddons/" + vr.ARMATURE: armor,
            f"Quests/{quest['EditorID']} - 000800_{name}.yaml": json.dumps(quest, indent=2)}


def verify_plugin(path):
    raw = path.read_bytes()
    header_end = 24 + struct.unpack_from("<I", raw, 4)[0]
    header, = wiring.plugin_records(raw[:header_end])
    masters = [v.rstrip(b"\0").decode() for k, v in header["fields"] if k == b"MAST"]
    base = path.name == CORE
    require(path.name in (CORE, vr.ADDON) and header["type"] == b"TES4" and header["flags"] == (512 if base else 0)
            and masters == (["Skyrim.esm"] if base else ["Skyrim.esm", CORE]), "Invalid master list or ESL flag")
    require(struct.unpack_from("<H", raw, 20)[0] == 44, "Old header")
    groups = {}
    pos = header_end
    while pos < len(raw):
        sig, size, key, kind = struct.unpack_from("<4sI4sI", raw, pos)
        record = pos + 24
        require(sig == b"GRUP" and kind == 0 and key not in groups and size >= 48 and pos + size <= len(raw)
                and raw[record:record+4] == key and size == 48 + struct.unpack_from("<I", raw, record + 4)[0]
                and struct.unpack_from("<H", raw, record + 20)[0] == 44, "Unexpected group or form version")
        groups[key] = raw[record:pos+size]
        pos += size
    require(set(groups) == {b"ARMA", b"QUST"}, "Unexpected record inventory")
    armor = groups[b"ARMA"]
    fields = dict(wiring.subrecords(armor[24:]))
    require(struct.unpack_from("<I", armor, 12)[0] == 0xCDD87 and fields.get(b"BOD2") == struct.pack("<II", 4, 2)
            and not {b"BODT", b"MO2T", b"MO3T"} & fields.keys(), "Invalid armor metadata")
    quest, = wiring.plugin_records(groups[b"QUST"])
    info = wiring.inspect_quest(quest, masters)
    if base:
        require(info["questForm"] == 0x01000800 and info["editorId"] == OBODY["EDITOR"]
                and info["nextAlias"] == 1 and not info["aliases"] and info["questData"] == "01000aff0000000000000000"
                and info["vmad"] == {"version": 5, "format": 2, "bindVersion": 2, "aliases": [], "scripts": [
                    {"name": "CLAWOBodySourceHost", "flags": 0, "properties": [
                        {"name": "IntegrationOptIn", "type": 5, "flags": 1, "data": True}]}]}, "OBody host changed")
    else:
        vr.verify_record(path, frozenset(vr.SEXES))
        wiring.validate_quest(info, wiring.recipe(), ordinary=True)
    return info["questForm"]


def build(folder, spriggit):
    folder.mkdir(parents=True)
    for name in (CORE, vr.ADDON):
        src = folder / "src" / Path(name).stem
        for relative, text in sources(name).items():
            path = src / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")
        subprocess.run([spriggit, "deserialize", "--InputPath", src, "--OutputPath", folder / name],
                       cwd=folder, check=True, timeout=120)
        ref = verify_plugin(folder / name)
        (folder / Path(name).with_suffix(".seq")).write_bytes(struct.pack("<I", ref))


def compile_scripts(folder, compiler, imports, obody, layout):
    src = folder / "papyrus"
    dst = folder / "Scripts"
    src.mkdir()
    dst.mkdir()
    for path in (*PHYSICS.joinpath("papyrus").glob("CLAWPhysics*.psc"),
                 vr.ROOT / "src/papyrus/obody/CLAWOBodySourceHost.psc",
                 vr.ROOT / "src/papyrus/claw/CLAWDistributionNative.psc"):
        copyfile(path, src / path.name)
    (src / "CLAWPhysicsData.psc").write_text(data_source(json.loads(layout.read_bytes())), encoding="ascii")
    copyfile(obody, src / "OBodyNative.psc")
    flags = src / "skyrim.flg"
    flags.write_text("Flag Hidden 0\nFlag Conditional 1\n", encoding="ascii")
    sources = sorted(src.glob("CLAW*.psc"))
    subprocess.run([compiler, "--game", "skyrim", "--async-read", "0", "--async-write", "0",
                    "--allow-unknown-events", "1", "--flags", flags, "--output", dst, "--import", imports,
                    *(s.name for s in sources)], cwd=src, check=True, timeout=120)
    require(len(sources) == 8 and {s.stem for s in sources} == {p.stem for p in dst.glob("*.pex")},
            "Incomplete Papyrus output")
    for path in dst.glob("*.pex"):
        pack.public_script(path)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    cli.add_argument("--spriggit", type=Path, required=True)
    for option in ("compiler", "imports", "obody", "layout"):
        cli.add_argument("--" + option, type=Path, required=True)
    args = cli.parse_args()
    build(args.out.resolve(), args.spriggit.resolve(strict=True))
    compile_scripts(args.out.resolve(), *(p.resolve(strict=True) for p in
                    (args.compiler, args.imports, args.obody, args.layout)))
