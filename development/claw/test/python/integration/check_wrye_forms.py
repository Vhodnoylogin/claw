"""Run Wrye Bash 315's actual Skyrim SE header warning on an extracted FOMOD.

Use an isolated Python process with the official Mopy directory and Wrye
dependencies on sys.path. No game profile or persistent Bash database needed.
"""
import argparse
import gettext
import struct
from pathlib import Path
from types import SimpleNamespace


def check_body(path):
    """The base plugin is a single uncompressed ARMA override."""
    data = path.read_bytes()
    group = 24 + struct.unpack_from("<I", data, 4)[0]
    pos = group + 24
    signature, size, flags, fid, _, version = struct.unpack_from("<4sIIIIH", data, pos)
    if (data[group:group+4] != b"GRUP" or flags & 0x40000 or
            (signature, fid, version) != (b"ARMA", 0xCDD87, 44) or
            pos + 24 + size != len(data)):
        raise ValueError("Unexpected CLAW werewolf override layout")
    pos += 24
    fields = {}
    while pos < len(data):
        tag, length = struct.unpack_from("<4sH", data, pos)
        pos += 6
        fields[tag] = data[pos:pos+length]
        pos += length
    if (pos != len(data) or fields.get(b"BOD2") != struct.pack("<II", 4, 2)
            or not {b"MOD2", b"MOD3"} <= fields.keys()
            or {b"MO2T", b"MO3T", b"BODT"} & fields.keys()):
        raise ValueError("Unexpected body slot, missing models or stale model data")


def check(game, package, legacy):
    gettext.install("bash")
    from bash import bolt, bush, bass
    from bash.game.skyrimse import SteamSkyrimSEGameInfo

    bush.game = SteamSkyrimSEGameInfo(bolt.GPath(str(game.resolve(strict=True))))
    SteamSkyrimSEGameInfo.init()
    from bash import bosh

    bass.dirs["mods"] = bolt.GPath(str(package.resolve(strict=True)))
    bosh.modInfos = SimpleNamespace(older_form_versions=set())
    expected = {
        "00 Base/CLAW.esp": ["Skyrim.esm"],
        "30 OBody Source/CLAW - OBody Integration.esp":
            ["Skyrim.esm", "CLAW.esp", "OBody.esp"],
    }
    for relative, masters in expected.items():
        path = (package / relative).resolve(strict=True)
        mod = bosh.ModInfo(bolt.GPath(str(path)))
        mod.readHeader()
        version = mod.header.header.form_version
        warned = mod.fn_key in bosh.modInfos.older_form_versions
        print(path.name, version, "older_form_versions", warned)
        if (version != (39 if legacy else 44) or warned != legacy
                or list(map(str, mod.header.masters)) != masters):
            raise ValueError(f"Unexpected header, warning or master list in {path}")
        if not legacy and path.name == "CLAW.esp":
            check_body(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("package", type=Path)
    parser.add_argument("--legacy-control", type=Path)
    args = parser.parse_args()
    check(args.game, args.package, False)
    if args.legacy_control:
        check(args.game, args.legacy_control, True)
