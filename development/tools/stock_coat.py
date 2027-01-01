"""Local experiment. Never ship the generated game asset."""
import argparse
import hashlib
import struct
from pathlib import Path

SOURCE = "f2f2bb21ea1a7ef4e41438176f7c60c696ddc01200c4097c0ed54c522a7cc2f1"
BASE = "textures/actors/character/werewolf/"
DWC = "textures/ogdwc/werewolf/"


WCS = "textures/megnoeu/werewolf/"
COATS = {
    "dwc-p001": ("p001_", "p001_"),
    "dwc-p005": ("p005_natural_", "p005-028_kk_"),
    **{"wcs-" + color: (color, None) for color in ("black", "blond", "brown", "grey", "red")},
}


def variant(source, coat, available):
    """Remap both body layers and head together or leave the stock coat intact."""
    if hashlib.sha256(source).hexdigest() != SOURCE:
        raise ValueError("Expected the unmodified SE/VR male werewolf NIF")
    diffuse, normal = COATS[coat]
    paths = {p.replace(chr(92), "/").lower() for p in available}
    replacements = {}
    for part in ("body", "head"):
        for suffix, prefix in (("", diffuse), ("_n", normal)):
            key = "werewolf" + part + suffix + ".dds"
            if prefix is None:
                continue  # WCS supplies diffuse maps only. Preserve native normals.
            target = (DWC + prefix + key if normal else
                      WCS + "werewolf" + part + diffuse + ".dds")
            if target not in paths:
                return source
            replacements[(BASE + key).encode()] = target.replace("/", chr(92)).encode()

    # This exact SSE header has three short exporter strings.
    cursor = source.index(b"\n") + 1
    blocks = struct.unpack_from("<I", source, cursor + 9)[0]
    cursor += 17
    for _ in range(3):
        cursor += 1 + source[cursor]
    types = []
    count = struct.unpack_from("<H", source, cursor)[0]
    cursor += 2
    for _ in range(count):
        size = struct.unpack_from("<I", source, cursor)[0]
        cursor += 4
        types.append(source[cursor:cursor + size])
        cursor += size
    indices = struct.unpack_from(f"<{blocks}H", source, cursor)
    sizes = cursor + blocks * 2
    cursor = sizes + blocks * 4
    strings = struct.unpack_from("<I", source, cursor)[0]
    cursor += 8
    for _ in range(strings):
        cursor += 4 + struct.unpack_from("<I", source, cursor)[0]
    cursor += 4 + 4 * struct.unpack_from("<I", source, cursor)[0]
    output = bytearray(source[:cursor])
    edits = 0
    for i, index in enumerate(indices):
        offset = sizes + i * 4
        size = struct.unpack_from("<I", source, offset)[0]
        block = source[cursor:cursor + size]
        cursor += size
        if types[index] == b"BSShaderTextureSet":
            data = bytearray(block[:4])
            pos = 4
            for _ in range(struct.unpack_from("<I", block)[0]):
                length = struct.unpack_from("<I", block, pos)[0]
                path = block[pos + 4:pos + 4 + length]
                pos += 4 + length
                new = replacements.get(path.lower().replace(b"\\", b"/"), path)
                edits += new != path
                data.extend(struct.pack("<I", len(new)) + new)
            if pos != size:
                raise ValueError("Unexpected texture block")
            block = data
            struct.pack_into("<I", output, offset, len(block))
        output.extend(block)
    if edits != (6 if normal else 3):
        raise ValueError("Incomplete body and head remap")
    return bytes(output) + source[cursor:]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("inventory", type=Path, help="One resolved Data-relative DDS path per line")
    parser.add_argument("output", type=Path)
    parser.add_argument("--coat", choices=sorted(COATS), required=True)
    args = parser.parse_args()
    original = args.stock.read_bytes()
    result = variant(original, args.coat, args.inventory.read_text(encoding="utf8").splitlines())
    with args.output.open("xb") as stream:
        stream.write(result)
    print("stock fallback" if result == original else args.coat)
