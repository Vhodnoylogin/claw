"""Compare the published pair and both 0.16 candidates with two pinned OStim packages.

Summing all FOMOD destinations gives a conservative union, not a request to
install mutually exclusive options. No game behavior or scene is inferred.
"""
import argparse
from contextlib import closing
from hashlib import file_digest
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
DEV = HERE.parents[3]
REPORT = HERE.parents[1] / "resources/compatibility"
sys.path[:0] = [str(HERE), str(DEV / "tools/release-builder/src"), str(DEV / "claw vr/src/components/vr-body")]
from package_016 import BASES, CONFIG, pack, unpack
import player_mesh as mesh
import record_reader
from surface_edits import trip_records
from qualification_016 import normalize, require

STANDALONE = "92dbe765116e6dc21612c6bf1fff8b1ceb2af920d84da2bee2cf6a23add4e1fa"
VR = "337a23bf4f3dd2973f0f3bdb01304691636491eae55612a70dcd4ee9e076ce9f"


def pinned(path, expected):
    with path.open("rb") as stream:
        require(file_digest(stream, "sha256").hexdigest() == expected, path.name)


def destinations(xml, files):
    paths = set()
    for entry in xml.iter():
        if entry.tag not in ("file", "folder"):
            continue
        src = normalize(entry.attrib["source"]).rstrip("/")
        dst = normalize(entry.attrib["destination"]).rstrip("/")
        if entry.tag == "file":
            require(src in files and dst, f"Missing or unmapped file {src}")
            paths.add(dst)
        else:
            members = [name[len(src)+1:] for name in files if name.startswith(src + "/")]
            require(members, f"Empty folder {src}")
            paths.update("/".join(filter(None, (dst, member))) for member in members)
    require(paths, "Empty installer")
    return paths


class Plugin(record_reader.PluginFile):
    """Keep all form keys even for record types outside the body reader's index."""
    def __init__(self, path):
        self.keys = set()
        super().__init__(path)

    def _record(self, pos, end):
        row = super()._record(pos, end)
        if row.signature != "TES4":
            self.keys.add(row.key.text())
        return row


def compare(standalone, vr, published, rc1, workspace, tool, rc2=None):
    pinned(standalone, STANDALONE)
    pinned(vr, VR)
    with ZipFile(standalone) as z:
        entries = [normalize(i.filename) for i in z.infolist() if not i.is_dir()]
        require(len(entries) == len(set(entries)), "Overlapping OStim members")
        plugin_path = workspace / "OStim.esp"
        plugin_path.write_bytes(z.read("OStim.esp"))
    with closing(Plugin(plugin_path)) as plugin:
        ostim_keys = plugin.keys
        masters = plugin.masters
    extension = pack.archive_inventory(tool, vr)
    extension = {p for p in extension if not any(f.startswith(p + "/") for f in extension)}
    both = set(entries) | extension
    require({x for x in both if x.endswith((".esp", ".esm", ".esl", ".bsa", "moduleconfig.xml"))}
            == {"ostim.esp"}, "Expected loose files and a single plugin")
    result = {"ostim": {"7.5.2a": STANDALONE, "vr7.5.2a-2": VR, "files": [len(entries), len(extension)],
                        "uniqueDestinations": len(both), "masters": masters, "records": len(ostim_keys)}}
    versions = [("0.15.0", published, BASES.values())]
    for tag, folder in (("rc1", rc1), ("rc2", rc2)):
        if folder is not None:
            candidate = json.loads((REPORT / (tag + "-016.json")).read_bytes())["packages"]
            versions.append(("0.16.0-" + tag, folder, [(k, v["sha256"]) for k, v in candidate.items()]))
    for version, folder, packages in versions:
        paths, keys, models, morphs, hashes = set(), set(), {}, {}, {}
        for name, digest in packages:
            pinned(folder / name, digest)
            hashes[name] = digest
            root = unpack(tool, folder / name, workspace / (version + "-" + name))
            files = {normalize(p.relative_to(root).as_posix()): p for p in root.rglob("*") if p.is_file()}
            paths.update(destinations(ET.parse(root / CONFIG).getroot(), files))
            for rel, path in sorted(files.items()):
                if rel.endswith((".esp", ".esl", ".esm")):
                    with closing(Plugin(path)) as mod:
                        require("ostim.esp" not in mod.masters, "New master")
                        keys.update(mod.keys)
                elif rel.endswith(".nif") and not rel.endswith("/skeleton.nif"):
                    nif = mesh.Nif(path.read_bytes())
                    shapes = mesh.ids(nif, "BSTriShape")
                    detail = []
                    for i in shapes:
                        if mesh.name(nif, i).casefold().endswith("genitals"):
                            block = nif.blocks[i]
                            flags = mesh.word(block, 12 + 4 * mesh.word(block, 4))
                            require(flags & 1, "Visible anatomy detail in " + rel)
                            detail.append(mesh.name(nif, i))
                    models[rel] = {"shapes": len(shapes), "hiddenDetail": detail}
                elif rel.endswith(".tri"):
                    _, tris = trip_records(path.read_bytes())
                    sliders = {k for _, rows in tris for k, _, _ in rows}
                    require(not any(m.casefold().startswith("clawcrotch") for m in sliders), rel)
                    morphs[rel] = len(sliders)
        require(not any(p.endswith(".bsa") for p in paths), "Unexpected packed assets")
        require("meshes/actors/character/character assets/1stperson_werewolf_hands.nif" in paths,
                "Missing installed first-person destination")
        result[version] = {"archives": hashes, "uniqueDestinations": len(paths), "records": len(keys),
                           "sharedPaths": sorted(both & paths), "sharedRecords": sorted(ostim_keys & keys),
                           "models": models, "positionMorphCounts": morphs}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("standalone", "vr", "published", "rc1", "rc2", "work"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--tool", default="7z")
    args = parser.parse_args()
    with TemporaryDirectory(dir=args.work) as tmp:
        output = compare(args.standalone, args.vr, args.published, args.rc1, Path(tmp), args.tool, args.rc2)
    require(output == json.loads((REPORT / "ostim-files-016.json").read_bytes()),
            "The archive comparison changed")
    print(json.dumps(output, indent=2))
