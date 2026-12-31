"""Produce detached stock CBPC receiver assets for one fitted VR capsule bank."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import tempfile

import profile_contract as contract

sys.path[:0] = [str(contract.ROOT / 'src/python' / part) for part in ('vr', 'build-tools')]
import body_resource
import breast_rig
from head_isolation import node_children
from head_split import Nif


SCHEMA = 'claw-vr-stock-contact-receivers/1'
SKELETON_PATH = Path('Meshes/Actors/WerewolfBeast/Character Assets/skeleton.nif')
MASTER_FILE = 'CBPCMasterConfig_CLAWVRContacts.txt'
TUNING_FILE = 'CBPConfig_CLAWVRContacts.txt'
TUNING_ALIAS = 'CLAW_VRContactReceiver'
WEREWOLF = 'IsRaceFormId(Skyrim.esm|0CDD84)'
STOCK = {
    'SKSE/Plugins/cbp.dll': '9585f78b2e4f1e09a3a33e1c7789e353caecd368738939b70ecd832b7792d729',
    'Scripts/CBPCPluginScript.pex': 'd779a91232b130647ff5dc462e8f86a727ac995a5dd12d7c8a518f1df482e271',
}
REQUIRED_CONFIGS = {'cbpcmasterconfig.txt', 'cbpcollisionconfig.txt', 'cbpconfig.txt',
                    'cbpcplayercollisioneventconfig.txt', 'cbpcsystem.ini'}
# Reference-free NiNode from the reviewed stock chest experiment. The parent
# shares its coordinate frame. No skinning, controller or Havok references.
IDENTITY_NODE = struct.Struct('<4I13f3I')
IDENTITY_TRANSFORM = (0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 0., 1., 1.)
NO_REF = 0xffffffff
IDENTITY_MATRIX = [[float(row == col) for col in range(4)] for row in range(4)]
# These neutral parameters reproduce the qualified stock chest recipe. The
# private nodes can receive contacts without adding force to the visible mesh.
TUNING = """Xmaxoffset 0
XmaxoffsetRot 0
Xminoffset 0
XminoffsetRot 0
Ymaxoffset 0
YmaxoffsetRot 0
Yminoffset 0
YminoffsetRot 0
Zmaxoffset 0
ZmaxoffsetRot 0
Zminoffset 0
ZminoffsetRot 0
collisionElastic 0
collisionElasticConstraints 1
collisionFriction 0.8
collisionMultipler 0
collisionMultiplerRot 0
collisionPenetration 0
collisionXmaxoffset 0
collisionXminoffset 0
collisionYmaxoffset 0
collisionYminoffset 0
collisionZmaxoffset 0
collisionZminoffset 0
damping 0.4
forceMultipler 0
gravityBias 0
gravityCorrection 0
linearX 0.3
linearXrotationX 1
linearXrotationY 0
linearXrotationZ 0
linearY 0.3
linearYrotationX 0
linearYrotationY 1
linearYrotationZ 0
linearZ 0.3
linearZrotationX 0
linearZrotationY 0
linearZrotationZ 1
rotationalX 0.03
rotationalY 0.03
rotationalZ 0.03
stiffness 0.15
stiffness2 0.02
timeStep 0.25
timeStepRot 0.25
timetick 15"""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pin(path):
    data = path.read_bytes()
    return {'path': str(path.resolve()), 'sha256': digest(data), 'bytes': len(data)}


def inputs_match(pins):
    if any(pin(Path(entry['path'])) != entry for entry in pins):
        raise ValueError('A pinned receiver input changed during the build')


def receiver_names(source_bones):
    nodes = {}
    for bone in sorted(set(source_bones)):
        readable = re.sub(r'\[[^\]]+\]', '', bone.removeprefix('NPC '))
        suffix = re.sub(r'[^A-Za-z0-9]', '', readable)
        nodes[bone] = ('CLAWContactChestReceiver' if bone == 'NPC Spine2 [Spn2]'
                       else 'CLAWContact' + suffix + 'Receiver')
        if not suffix or len(nodes[bone]) > 63:
            raise ValueError(f'Invalid private receiver name for {bone!r}')
    if not nodes or len({name.casefold() for name in nodes.values()}) != len(nodes):
        raise ValueError('The fitted bones must have distinct private receiver names')
    return nodes


def config_payload(nodes, *, player_only):
    condition = WEREWOLF + (' AND IsPlayer()' if player_only else '')
    rows = [f'{receiver}={TUNING_ALIAS}={condition}' for receiver in nodes.values()]
    return {
        MASTER_FILE: '\n'.join(['[ConfigMap]', *rows]) + '\n',
        TUNING_FILE: ''.join(f'{TUNING_ALIAS}.{row}\n' for row in TUNING.splitlines()),
    }


def provider_inputs(provider, nodes, extra_config_dirs, *, reference_build=True):
    identities = list(map(pin, (provider / relative for relative in STOCK)))
    if reference_build and any(entry['sha256'] != expected for entry, expected in zip(identities, STOCK.values())):
        raise ValueError('Expected reviewed stock CBPC 1.7.2 VR native and Papyrus files')
    stock_configs = provider / 'SKSE/Plugins'
    namespaces = set(map(str.casefold, nodes.values())) | {TUNING_ALIAS.casefold()}
    token = re.compile(r'(?<![A-Za-z0-9_])(?:' + '|'.join(sorted(namespaces)) + r')(?![A-Za-z0-9_])',
                       re.IGNORECASE | re.ASCII)
    entries = []
    for folder in (stock_configs, *extra_config_dirs):
        found_names = set()
        for path in sorted(folder.iterdir()):
            name = path.name.casefold()
            if not name.startswith('cbp') or path.suffix.casefold() not in {'.txt', '.ini'}:
                continue
            if name in found_names:
                raise ValueError(f'CBPC config filenames collide under case folding: {path}')
            found_names.add(name)
            if name in {MASTER_FILE.casefold(), TUNING_FILE.casefold()}:
                raise ValueError(f'An existing file uses the CLAW receiver configuration path: {path}')
            data = path.read_bytes()
            decoded = data.decode('utf-16') if data.startswith((b'\xff\xfe', b'\xfe\xff')) else data.decode('latin-1')
            if token.search(decoded):
                raise ValueError(f'An existing provider config refers to a private CLAW receiver or tuning alias: {path}')
            entries.append({'path': str(path.resolve()), 'sha256': digest(data), 'bytes': len(data)})
        if folder == stock_configs and REQUIRED_CONFIGS - found_names:
            raise ValueError('Required stock CBPC files are missing: ' + ', '.join(sorted(REQUIRED_CONFIGS - found_names)))
    return identities + entries


def native_snapshot(nif):
    return {name: {
        'id': node.id,
        'parent': node.parent.name if node.parent else None,
        'parentId': node.parent.id if node.parent else None,
        'childCount': node.properties.childCount,
        'flags': node.properties.flags,
        'local': breast_rig.matrix(node.transform).tolist(),
        'world': breast_rig.matrix(node.global_transform).tolist(),
    } for name, node in nif.nodes.items()}


def identity_leaf(name_index):
    return IDENTITY_NODE.pack(name_index, 0, NO_REF, 14, *IDENTITY_TRANSFORM, NO_REF, 0, 0)


def append_child(raw, index):
    offset, children = node_children(raw)
    end = offset + 4 + 4 * len(children)
    return raw[:offset] + struct.pack('<I', len(children) + 1) + raw[offset+4:end] + struct.pack('<I', index) + raw[end:]


def graft(source, names, native):
    nif = Nif(source)
    if nif.bytes() != source:
        raise ValueError('The base skeleton cannot be losslessly reopened')
    string_names = [name.decode('utf-8').casefold() for name in nif.strings]
    if set(string_names) & {name.casefold() for name in names.values()}:
        raise ValueError('A private receiver name already exists in the base skeleton')
    # A native name dictionary does not reveal duplicate raw node names.
    raw_nodes = {}
    for index, block in enumerate(nif.blocks):
        if nif.kind(index) in {'NiNode', 'BSFadeNode'}:
            name_index, = struct.unpack_from('<I', block)
            if name_index == NO_REF:
                continue
            key = string_names[name_index]
            raw_nodes.setdefault(key, []).append(index)
    leaves = []
    for parent, receiver in names.items():
        entry = native.get(parent)
        if entry is None or raw_nodes.get(parent.casefold()) != [entry['id']] or nif.kind(entry['id']) != 'NiNode':
            raise ValueError(f'Cannot identify one plain NiNode for fitted owner {parent!r}')
        name_index = nif.name(receiver)
        leaf = nif.append('NiNode', identity_leaf(name_index))
        nif.blocks[entry['id']] = append_child(nif.blocks[entry['id']], leaf)
        leaves.append({'receiver': receiver, 'fitBone': parent, 'block': leaf, 'parentBlock': entry['id']})
    return nif.bytes(), leaves


def verify_graft(source, candidate, leaves):
    before, after = Nif(source), Nif(candidate)
    parents = {row['parentBlock']: row for row in leaves}
    if (after.bytes() != candidate or after.footer != before.footer
            or after.count_offset != before.count_offset
            or after.prefix[:after.count_offset] != before.prefix[:before.count_offset]
            or after.prefix[after.count_offset+4:] != before.prefix[before.count_offset+4:]
            or after.type_names != before.type_names
            or after.kinds[:len(before.kinds)] != before.kinds
            or after.strings != before.strings + [row['receiver'].encode('ascii') for row in leaves]
            or len(after.blocks) != len(before.blocks) + len(leaves)):
        raise ValueError('The receiver skeleton changed the existing NIF tables')
    for index, initial in enumerate(before.blocks):
        expected = append_child(initial, parents[index]['block']) if index in parents else initial
        if after.blocks[index] != expected:
            raise ValueError(f'Unexpected modification of original skeleton block {index}')
    for offset, row in enumerate(leaves):
        index = len(before.blocks) + offset
        if (row['block'] != index or after.kind(index) != 'NiNode'
                or after.blocks[index] != identity_leaf(len(before.strings) + offset)):
            raise ValueError(f'Receiver {row["receiver"]} is not a reference-free identity leaf')
    return {'originalBlockCount': len(before.blocks),
            'unchangedOriginalBlockCount': len(before.blocks) - len(parents),
            'unchangedHavokBlockCount': sum(before.kind(i).startswith('bhk') for i in range(len(before.blocks)))}


def verify_native(before, after, leaves):
    expected = {name: dict(entry) for name, entry in before.items()}
    for row in leaves:
        parent = row['fitBone']
        original = expected[parent]
        original['childCount'] += 1
        expected[row['receiver']] = {
            'id': row['block'], 'parent': parent, 'parentId': row['parentBlock'], 'childCount': 0,
            'flags': 14, 'local': IDENTITY_MATRIX, 'world': original['world']}
    if after != expected:
        raise ValueError('Native skeleton reopening disagrees with the preserved nodes and identity receivers')


def validate_fitted_bodies(model, body_pins):
    # The digest identifies the fitted world asset regardless of its current
    # path. One copy can cover two byte-identical actor weight endpoints.
    expected = {item['sha256'] for item in model['sourceInputs']
                if Path(item.get('path', '')).suffix.casefold() == '.nif'
                and item['sha256'] != model['supportDeclaration']['skeletonSha256']}
    if not expected or expected - {item['sha256'] for item in body_pins}:
        raise ValueError('Palette check must include all distinct world NIFs pinned by the fitted model')


def palette_readback(api, bodies, names):
    folded = {name.casefold() for name in names.values()}
    snapshots = []
    for path in bodies:
        nif = api.NifFile(str(path))
        shapes = list(nif.shapes)
        if not shapes or not any(shape.bone_names for shape in shapes):
            raise ValueError(f'Body is missing a readable skin palette: {path}')
        occupied = {name.casefold() for name in nif.nodes}
        for shape in shapes:
            occupied.add(shape.name.casefold())
            occupied.update(bone.casefold() for bone in shape.bone_names)
        if occupied & folded:
            raise ValueError(f'A private receiver aliases a body node, shape or skin bone: {path}')
        snapshots.append({'input': pin(path), 'shapeCount': len(shapes), 'matchingReceiverSkinBones': 0})
    return snapshots


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def build(model_file, skeleton, provider, bodies, pynifly, output, *, player_only=False, extra_config_dirs=()):
    source_paths = [model_file, skeleton, *bodies]
    input_roots = [provider / 'cbp.dll', pynifly / 'NiflyDLL.dll']
    input_roots += [folder / MASTER_FILE for folder in extra_config_dirs]
    out = body_resource.safe_output(output, source_paths + input_roots)
    if not bodies or len(set(path.resolve() for path in bodies)) != len(bodies):
        raise ValueError('Provide the exact distinct world and first-person NIFs for the palette check')
    source_pins = list(map(pin, source_paths))
    model = body_resource.read_json(model_file)
    contract.host.validate_fitted_model(model)
    support = model.get('supportDeclaration')
    if (model['schemaVersion'] != 3 or not str(model.get('supportProfile', '')).startswith('vr-')
            or not support or support['skeletonSha256'] != source_pins[1]['sha256']):
        raise ValueError('Expected a schema-3 VR model signed for the exact base skeleton')
    validate_fitted_bodies(model, source_pins[2:])
    names = receiver_names(slot['node'] for slot in model['slots'])
    provider_pins = provider_inputs(provider, names, extra_config_dirs)
    reader_pins = [pin(pynifly / relative) for relative in ('NiflyDLL.dll', 'pyn/pynifly.py')]
    api, *_ = breast_rig.load_pynifly(pynifly)
    palettes = palette_readback(api, bodies, names)
    source = skeleton.read_bytes()
    before = native_snapshot(api.NifFile(str(skeleton)))
    candidate, leaves = graft(source, names, before)
    raw_proof = verify_graft(source, candidate, leaves)
    layout = {'schema': SCHEMA, 'modelIdentity': model['modelIdentity'],
              'skeletonSha256': digest(candidate), 'nodes': names}
    config = config_payload(names, player_only=player_only)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='receivers-', dir=out.parent) as temporary:
        stage = Path(temporary) / 'output'
        payload = stage / 'payload'
        target = payload / SKELETON_PATH
        target.parent.mkdir(parents=True)
        target.write_bytes(candidate)
        verify_native(before, native_snapshot(api.NifFile(str(target))), leaves)
        plugins = payload / 'SKSE/Plugins'
        plugins.mkdir(parents=True)
        for name, content in config.items():
            (plugins / name).write_bytes(content.encode('ascii'))
        write_json(stage / 'receiver-layout.json', layout)
        if provider_inputs(provider, names, extra_config_dirs) != provider_pins:
            raise ValueError('The CBPC configuration inventory changed during the build')
        inputs_match(source_pins + reader_pins)
        report = {
            'schema': 'claw-vr-stock-contact-receiver-build/1',
            'model': source_pins[0],
            'baseSkeleton': source_pins[1],
            'readbackBodies': palettes,
            'providerFilesObserved': provider_pins,
            'scope': 'player-werewolf' if player_only else 'werewolves',
            'nifReader': reader_pins,
            'rawProof': raw_proof,
            'leaves': leaves,
            'slots': [{'slot': index, 'fitBone': slot['node'], 'receiver': names[slot['node']],
                       'shape': 'capsule', 'sexMask': slot['sexMask']}
                      for index, slot in enumerate(model['slots'])],
            'outputs': {file.relative_to(stage).as_posix(): {'sha256': digest(file.read_bytes()), 'bytes': file.stat().st_size}
                        for file in sorted(stage.rglob('*')) if file.is_file()},
            'runtimeQualified': False,
        }
        write_json(stage / 'receiver-build.json', report)
        stage.rename(out)
    return layout, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('--model', '--skeleton', '--provider-dir', '--pynifly', '--out'):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument('--body', type=Path, action='append', required=True,
                        help='Exact fitted world or equipped first-person body NIF. Repeat for all bundled variants.')
    parser.add_argument('--provider-config-dir', type=Path, action='append', default=[],
                        help='Also check a detached effective or foreign CBPC config directory. Repeat as needed.')
    parser.add_argument('--player-only', action='store_true', help='Only bind the player werewolf (isolated fixture).')
    args = parser.parse_args(argv)
    try:
        layout, report = build(args.model, args.skeleton, args.provider_dir, args.body, args.pynifly, args.out,
                               player_only=args.player_only, extra_config_dirs=args.provider_config_dir)
    except (ValueError, OSError, KeyError, IndexError, struct.error) as error:
        parser.exit(2, f'Stock receiver build refused: {error}\n')
    print(f'{len(layout["nodes"])} identity receivers for {len(report["slots"])} fitted capsule slots')
    print(args.out.resolve() / 'receiver-layout.json')


if __name__ == '__main__':
    main()
