"""Build an offline, disposable two-creature plugin from the installed master.

The normal wolf uses the race skin. EncWolf otherwise selects the black variant.
The separate werewolf uses the CLAW model on the vanilla race. Neither witness
inherits an encounter faction, inventory, combat package or startup script.
"""
from pathlib import Path
from struct import pack

from autotest_geometry import require
from prepare_graphless_werewolf_fixture import record, records, sub, subs

PLUGIN = "test_CLAW_CreatureMotion.esp"
CELL = 0x32AE7
SPECIES = ("wolf", "werewolf")
TEMPLATES = (0x23ABE, 0x23ABC)
RACES = (0x1320A, 0xCDD84)


def form(value):
    return pack("<I", value)


def group(label, kind, data):
    return b"GRUP" + form(len(data) + 24) + label + form(kind) + bytes(8) + data


def witness(i, data):
    fields = subs(data)
    require(dict(fields)[b"RNAM"] == form(RACES[i]), "Wrong creature template")
    name = SPECIES[i].encode("ascii")
    omitted = {b"VMAD", b"SNAM", b"INAM", b"WNAM", b"DOFT", b"DPLT", b"PKID", b"CNTO", b"COCT"}
    parts = []
    for key, value in fields:
        if key in omitted:
            continue
        if key == b"EDID":
            value = b"test_CLAW_Motion_" + name + b"\0"
        elif key == b"FULL":
            value = b"CLAW test " + name + b"\0"
        elif key == b"ACBS":
            value = form(0x12) + value[4:]  # essential, no respawn, no templates
        elif key == b"AIDT":
            value = bytes(len(value))
        elif key == b"NAM7":
            value = pack("<f", 100.)
        parts.append(sub(key, value))
    return b"".join(parts)


def build(master):
    wanted = {CELL, *TEMPLATES}
    source = {r["form"]: r for r in records(Path(master).read_bytes()) if r["form"] in wanted}
    require(source.keys() == wanted and source[CELL]["type"] == b"CELL", "Missing QASmoke or NPC")
    npcs, refs = [], []
    for i, actor in enumerate(TEMPLATES):
        require(source[actor]["type"] == b"NPC_", "Missing NPC base")
        base = 0x02000800 + i
        npcs.append(record(b"NPC_", base, witness(i, source[actor]["raw"])))
        placed = (sub(b"EDID", b"test_CLAW_Motion_Ref_" + SPECIES[i].encode("ascii") + b"\0")
                  + sub(b"NAME", form(base))
                  + sub(b"DATA", pack("<6f", -478. + 230. * i, 2165., 6980., 0., 0., 3.14)))
        refs.append(record(b"ACHR", 0x02000900 + i, placed, 0x400))
    cell = b"".join(sub(k, b"QASmoke\0" if k == b"FULL" else v) for k, v in subs(source[CELL]["raw"]))
    children = group(form(CELL), 6, group(form(CELL), 8, b"".join(refs)))
    block = record(b"CELL", CELL, cell, source[CELL]["flags"] & ~0x40000) + children
    header = sub(b"HEDR", pack("<fII", 1.7, 11, 0xA00)) + sub(b"CNAM", b"CLAW offline test fixture\0")
    for master_name in (b"Skyrim.esm", b"Update.esm"):
        header += sub(b"MAST", master_name + b"\0") + sub(b"DATA", bytes(8))
    blob = (record(b"TES4", 0, header) + group(b"NPC_", 0, b"".join(npcs))
            + group(b"CELL", 0, group(form(1), 2, group(form(9), 3, block))))
    require([r["form"] for r in records(blob)] == [0, 0x02000800, 0x02000801, CELL, 0x02000900, 0x02000901],
            "Unexpected records in test plugin")
    return blob
