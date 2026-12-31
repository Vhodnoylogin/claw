"""Run Wrye Bash 315's actual Skyrim SE header warning on an extracted FOMOD.

Use an isolated Python process with the official Mopy directory and Wrye
dependencies on sys.path. No game profile or persistent Bash database needed.
"""
import argparse
import gettext
from pathlib import Path
from types import SimpleNamespace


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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("package", type=Path)
    parser.add_argument("--legacy-control", type=Path)
    args = parser.parse_args()
    check(args.game, args.package, False)
    if args.legacy_control:
        check(args.game, args.legacy_control, True)
