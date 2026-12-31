"""Build Skyrim VR's single player slot from two reviewed, skinned SSE bodies.

The file is a template. Neither family is visible until the SKSE plugin selects
the current player's shapes on an attached clone. Shared bone nodes are resolved
by name, never by assuming matching block order between the two source meshes.
"""
from hashlib import sha256
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[4] / "claw"
sys.path[:0] = [str(ROOT/'src/python/build-tools'), str(ROOT/'src/python/vr')]
from head_split import Nif

PINS = {
    "male": "34c280773d04449eb62b92e64e4f87fa4fac11e0115e895e8ff43050aca849d0",
    "female": "dcda618f72a979a26672062ab944c310004523af3158980457f7987b20f67eb3",
}
PREFIX = {"male": "CLAW_M_", "female": "CLAW_F_"}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def word(block, at):
    return struct.unpack_from("<I", block, at)[0]


def set_word(block, at, value):
    struct.pack_into("<I", block, at, value)


def name(nif, index):
    return nif.strings[word(nif.blocks[index], 0)].decode("ascii")


def ids(nif, kind):
    return [i for i in range(len(nif.blocks)) if nif.kind(i) == kind]


def children(nif):
    root = nif.blocks[0]
    count = word(root, 72)
    check(nif.kind(0) == "NiNode" and len(root) == 80 + count * 4 and word(root, len(root)-4) == 0,
          "Unexpected root layout")
    return list(struct.unpack_from(f"<{count}I", root, 76))


def mark(nif, sex):
    shapes = ids(nif, "BSTriShape")
    check(len(shapes) == (21 if sex == "female" else 22) and set(shapes) <= set(children(nif)),
          "Expected one flat player body")
    for i in shapes:
        b = bytearray(nif.blocks[i])
        check(len(b) == 124 and word(b, 4) == 1, "Unexpected player geometry")
        set_word(b, 0, nif.name(PREFIX[sex] + name(nif, i)))
        set_word(b, 16, word(b, 16) | 1)
        nif.blocks[i] = bytes(b)


def append_male(dst, src):
    # The female skeleton includes all male nodes and five extra chest nodes.
    by_name = {name(dst, i): i for i in ids(dst, "NiNode")}
    refs = {i: by_name[name(src, i)] for i in ids(src, "NiNode")}
    check(len(set(refs.values())) == len(refs) and refs[0] == 0, "Ambiguous skin node")
    for i, j in refs.items():
        a, b = src.blocks[i], dst.blocks[j]
        check(a[4:16] == b[4:16] and a[68:72] == b[68:72] and
              max(abs(x-y) for x, y in zip(struct.unpack_from("<13f", a, 16),
                                           struct.unpack_from("<13f", b, 16))) < 0.00002,
              "Incompatible bone transforms")
    for i, data in enumerate(src.blocks):
        if i in refs:
            continue
        kind = src.kind(i)
        if kind not in dst.type_names:
            dst.type_names.append(kind)
        refs[i] = dst.append(kind, data)

    for i, j in refs.items():
        kind = src.kind(i)
        if kind in {"NiNode", "NiSkinData", "NiSkinPartition", "BSShaderTextureSet", "NiAlphaProperty"}:
            continue
        b = bytearray(src.blocks[i])
        strings, links = [], []
        if kind == "BSTriShape":
            strings = [0]
            links = [8, 92, 96, 100]
        elif kind in {"BSDismemberSkinInstance", "NiSkinInstance"}:
            links = [0, 4, 8, *range(16, 16 + word(b, 12)*4, 4)]
        elif kind == "BSLightingShaderProperty":
            check(b[4:16] == struct.pack("<iIi", -1, 0, -1), "Unexpected shader references")
            links = [40]
        elif kind == "NiStringExtraData":
            strings = [0, 4]
        else:
            raise ValueError("Unreviewed block " + kind)
        for pos in strings:
            set_word(b, pos, dst.name(src.strings[word(b, pos)].decode("ascii")))
        for pos in links:
            ref = word(b, pos)
            if ref != 0xFFFFFFFF:
                set_word(b, pos, refs[ref])
        dst.blocks[j] = bytes(b)

    root = dst.blocks[0]
    merged = children(dst) + [refs[i] for i in children(src) if src.kind(i) == "BSTriShape"]
    dst.blocks[0] = root[:72] + struct.pack(f"<I{len(merged)}II", len(merged), *merged, 0)


def shape_data(nif, index):
    """Compare each packed skin, partition, bind order, shader and material."""
    shape = nif.blocks[index]
    extra, skin, shader, alpha = (word(shape, p) for p in (8, 92, 96, 100))
    inst = nif.blocks[skin]
    data, partition, root, count = struct.unpack_from("<4I", inst)
    bones = [name(nif, word(inst, 16+4*k)) for k in range(count)]
    material = nif.blocks[shader]
    tex = word(material, 40)
    tri = nif.blocks[extra]
    check(nif.kind(extra) == "NiStringExtraData" and nif.strings[word(tri, 0)] == b"BODYTRI"
          and nif.kind(data) == "NiSkinData" and nif.kind(partition) == "NiSkinPartition"
          and nif.kind(shader) == "BSLightingShaderProperty" and nif.kind(tex) == "BSShaderTextureSet"
          and root == 0, "Bad skin, TRI or shader reference")
    return (shape[4:8], shape[12:16], word(shape, 16) | 1, shape[20:92], shape[104:],
            nif.strings[word(tri, 4)], nif.kind(skin), inst[16+4*count:], bones, nif.blocks[data],
            nif.blocks[partition], material[:40], material[44:], nif.blocks[tex],
            None if alpha == 0xFFFFFFFF else nif.blocks[alpha])


def build(male, female):
    inputs = dict(male=male, female=female)
    check({k: sha256(data).hexdigest() for k, data in inputs.items()} == PINS, "Unexpected player inputs")
    sources = {k: Nif(data) for k, data in inputs.items()}
    expected = {PREFIX[sex]+name(nif, i): shape_data(nif, i)
                for sex, nif in sources.items() for i in ids(nif, "BSTriShape")}
    for sex, nif in sources.items():
        mark(nif, sex)
    result = sources["female"]
    append_male(result, sources["male"])
    raw = result.bytes()
    actual = Nif(raw)
    shapes = ids(actual, "BSTriShape")
    check(len(shapes) == len(expected) == 43 and set(shapes) <= set(children(actual)) and
          all(word(actual.blocks[i], 16) & 1 for i in shapes) and
          {name(actual, i): shape_data(actual, i) for i in shapes} == expected,
          "Combined player template does not preserve both sources")
    return raw
