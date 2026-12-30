"""Check file visibility in the VR body and its paired world model with MorphBench."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

VR = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(VR / 'src/components/vr-body'))
sys.path.insert(0, str(VR.parent / 'claw/test/python/integration'))
from vr_dispatch import LEGACY_ALIAS, SEXES, bodytri_path, require_static_nif, resource_layout, resource_paths

WORLD = 'Meshes/Actors/WerewolfBeast/Character Assets'
RIG = WORLD + '/skeleton.nif'
SE_READER = 'SKSE/Plugins/CLAWStockFsmpMatrixReader.dll'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def visibility(report, expected_hidden):
    """Reject incomplete ancestry, viewer overrides and even equal-size swaps."""
    require(report['scope'] == 'nif-file' and report['runtimeEvaluated'] is False
            and report['respectFileVisibility'] and not report['showFileHidden']
            and report['complete'], 'File visibility is not authoritative for this preview')
    rows = report['shapes']
    names = {row['name'] for row in rows}
    require(rows and len(names) == len(rows), 'Empty or ambiguous shape inventory')
    hidden = set()
    for row in rows:
        require(row['state'] in ('hidden', 'visible') and row['complete'] and row['viewerVisible']
                and row['inspectionVisible'] is (row['state'] == 'visible'), 'Incomplete or overridden visibility')
        if row['state'] == 'hidden':
            hidden.add(row['name'])
    require(hidden == expected_hidden, f'Unexpected visibility for {sorted(hidden ^ expected_hidden)}')
    return names - hidden


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def player_alias(body, sex, expected):
    """Check the single profile-wide alias against the intended player, independently of its filename."""
    path = body / LEGACY_ALIAS
    require(path.is_file(), f'Missing player profile mesh: {LEGACY_ALIAS}')
    actual = digest(path)
    require(actual == expected[resource_paths(sex, 1)], f'Wrong player mesh for the {sex} profile')
    return dict(sex=sex, path=LEGACY_ALIAS, sha256=actual)


def static_winners(data, winners):
    for name, value in winners.items():
        path = data / name
        require(path.is_file() and digest(path) == value, f'Missing or overridden {name}')
    require(not (data / SE_READER).exists(), 'SE reader present in the VR profile')


def autotest_pins(roots, world, addon, skeleton):
    """Bind the reviewed resources to their physical suppliers for the launch VFS check."""
    core, body, xp32 = roots
    require(all(root.is_absolute() and root.is_dir() and '..' not in root.parts for root in roots),
            'Use absolute installed mod roots')
    require(len({root.resolve() for root in roots}) == 3, 'Use separate physical core, VR and XP32 folders')
    pins = []
    for folder, files in ((core, world), (body, addon), (xp32, {RIG: skeleton})):
        for name, expected in sorted(files.items()):
            path = folder / name
            require(path.is_file() and digest(path) == expected, f'Wrong physical input for {name}')
            pins.append(dict(path=name, real=str(path), sha256=expected))
    return [*pins, dict(path=SE_READER, absent=True)]


def installed_profile(args, profile, expected):
    """Check winners in one resolved Data tree, even when the reference XP32 is correct."""
    require(args.player_sex in SEXES and args.core.resolve() == args.body.resolve(),
            'The packaged profile needs the player sex and one resolved Data tree')
    sys.path.insert(0, str(VR.parent / 'tools/release-builder/src'))
    from package_vr import resource_pins, selection_pin, runtime_metadata, vr

    receipt = json.loads(args.vr_receipt.read_bytes())
    source = json.loads(args.manifest.read_bytes())['sourceVersion']
    base = receipt['staticCore']
    # The original dev.1 used the split-torso preview manifest before direct archive imports.
    historical = 'selectionSha256' not in base and 'version' not in base
    if historical and source == '0.14.0-dev':
        require(receipt['resourceManifestSha256'] == '12672176ccfd2464aa2240271fa70000c45187e37f91d237280ecd63e605ab04'
                and base['sha256'] == '9d2202f47db20acaab316ab990bba5f9131f2f50f15e79104f2308dde39565b2',
                'Unrecognized historical VR input')
        source = vr.STATIC_CORE
    require(source in vr.PREVIEWS and receipt['version'] == vr.PREVIEWS[source] and receipt['coreVersion'] == source
            and ((historical and source == vr.STATIC_CORE)
                 or (base.get('version') == source and base.get('selectionSha256') == selection_pin(source)))
            and receipt['staticCore']['motion'] == 'off/off' and receipt['playerFSMP'] is False
            and receipt['includesCBPCProfile'] is False
            and receipt['resourceManifestSha256'] == digest(args.manifest), 'Wrong static VR build receipt')
    installed = receipt['installedSha256'][args.player_sex]
    pins = resource_pins(source)
    require(set(installed) == {*expected, vr.ADDON, vr.NATIVE, vr.NOTICE, LEGACY_ALIAS}
            and all(installed[name] == value for table in (expected, pins) for name, value in table.items())
            and installed[vr.NATIVE] == receipt['members']['shared/' + vr.NATIVE]['sha256']
            and installed[LEGACY_ALIAS] == expected[resource_paths(args.player_sex, 1)],
            'The installed selection differs from the reviewed VR body')
    winners = {RIG: profile['skeletonSha256'], vr.ADDON: pins[vr.ADDON], vr.NATIVE: installed[vr.NATIVE]}
    static_winners(args.body, winners)
    require(runtime_metadata(args.body / vr.NATIVE, source) == receipt['skseMetadata'], 'Wrong VR runtime metadata')
    result = dict(receiptSha256=digest(args.vr_receipt), winners=winners)
    if getattr(args, 'autotest_roots', None):
        world = {f'{WORLD}/{sex}bodywerewolf{suffix}': profile['inputSha256'][sex + 'bodywerewolf' + suffix]
                 for sex in SEXES for suffix in ('_0.nif', '_1.nif', '.tri')}
        addon = {k: v for k, v in installed.items() if k != vr.NOTICE}
        result['vfs_pins'] = autotest_pins(args.autotest_roots, world, addon, winners[RIG])
    return result


def inspect_body(bench, model, tri, skeleton, expected, tri_path, hidden, count):
    require((digest(model), digest(tri)) == expected, 'Unexpected NIF or TRI')
    require_static_nif(model.read_bytes(), expected_tri=tri_path)
    bench.open(model, tri, skeleton)
    bench.respect_file_visibility(True)
    report = bench.file_visibility()
    visible = visibility(report, hidden)
    require(set(bench.visible_shapes()) == visible and not bench.model.scene_graph_issues,
            'Preview selection differs from effective NIF visibility')
    require((bench.model.source_sha256, bench.morph_binding()['triSha256']) == expected
            and set(bench.model.body_tri_bindings) == {tri_path}
            and len(bench.morphs()) == count, 'Wrong loaded mesh, BODYTRI binding or morph set')
    sizes = {name: [shape.vertex_count, shape.triangle_count] for name, shape in bench.model.shapes.items()}
    require(set(sizes) == visible | hidden, 'Mesh sizes and visibility describe different shapes')
    return dict(nif=expected[0], tri=expected[1], visible=sorted(visible), hidden=sorted(hidden), sizes=sizes,
                morphs=sorted(bench.morphs()), blocks={r['name']: r['block'] for r in report['shapes']})


def probes(bench, selections=None):
    """Read the original palette indices and bind transforms, including sparsely bound shapes."""
    from autotest_geometry import topology
    from player_scene import PROBES

    rows = {}
    for name, ids in (PROBES if selections is None else selections).items():
        shape = bench.model.shape(name)
        bones = bench.shape_bone_names(name)
        require(name in bench.visible_shapes() and len(bones) == len(set(bones))
                and len(ids) == len(set(ids)) and min(ids) >= 0 and max(ids) < shape.vertex_count,
                f'Invalid player probe on {name}')
        palette = [shape.bone(bone).weights for bone in bones]
        weights = [{i: float(w) for i, row in enumerate(palette) if (w := row.get(ix))} for ix in ids]
        require(all(0 < len(row) <= 4 for row in weights), f'Invalid player weights on {name}')
        rows[name] = dict(name=name, vertices=shape.vertex_count, triangles=shape.triangle_count,
                          topology=topology(shape.tris), indices=ids, weights=weights, bones=bones,
                          binds={bone: frame.tolist() for bone, frame in shape.skin_to_bone.items()})
    return rows


def check(args):
    sys.path.insert(0, str(args.morphbench.resolve()))
    from morphbench import Config, MorphBench

    recipe = VR / 'resources/current-014-chest.json'
    profile = json.loads(recipe.read_bytes())
    manifest = json.loads(args.manifest.read_bytes())
    expected = resource_layout(manifest)
    alias = player_alias(args.body, args.player_sex, expected) if args.player_sex else None
    installed = installed_profile(args, profile, expected) if args.vr_receipt else None
    require(manifest['maleAnatomy'] == 'hidden' and profile['hideMaleAnatomy'],
            'Expected the ordinary hidden male anatomy option')
    require(digest(args.skeleton) == profile['skeletonSha256'], 'Wrong reference skeleton')
    runs = {}
    with TemporaryDirectory() as tmp:
        config = Config(Path(tmp) / 'config.json')
        config.set('pynifly', str(args.pynifly.resolve()))
        bench = MorphBench(config)
        for sex in SEXES:
            hidden = {'genitals'} if sex == 'male' else set()
            mask = set(profile['hiddenShapes'])
            count = profile['publicMorphCount'][sex]
            tri = args.core / WORLD / (sex + 'bodywerewolf.tri')
            path = str(tri.relative_to(args.core / 'Meshes')).replace('/', '\\').lower()
            for i in (0, 1):
                model = tri.with_name(f'{tri.stem}_{i}.nif')
                hashes = tuple(profile['inputSha256'][p.name] for p in (model, tri))
                world = inspect_body(bench, model, tri, args.skeleton, hashes, path, hidden, count)
                names = resource_paths(sex, i), resource_paths(sex)
                player = inspect_body(bench, args.body / names[0], args.body / names[1], args.skeleton,
                                      tuple(expected[n] for n in names), bodytri_path(sex), hidden | mask, count)
                require(set(player['visible']) == set(world['visible']) - mask
                        and {'head', 'mouth', 'eyes'} <= set(world['visible'])
                        and {'body', 'body_CLAWChest', 'claws'} <= set(player['visible'])
                        and player['morphs'] == world['morphs'], 'Inconsistent visible body or public morphs')
                runs[f'{sex}-{i}'] = dict(world=world, firstPerson=player)
                if alias and sex == args.player_sex and i == 1:
                    alias['probes'] = probes(bench)
    return dict(scope='nif-file', runtimeEvaluated=False, playerProfile=alias, installedProfile=installed,
                manifestSha256=digest(args.manifest),
                recipeSha256=digest(recipe), skeletonSha256=profile['skeletonSha256'], cases=runs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('core', 'body', 'manifest', 'skeleton', 'morphbench', 'pynifly', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--player-sex', choices=SEXES, help='Require the matching fixed alias in the resolved body tree')
    parser.add_argument('--vr-receipt', type=Path, help='Check the installed XP32, VR runtime and armor against this build')
    parser.add_argument('--autotest-roots', type=Path, nargs=3, metavar=('CORE', 'VR', 'XP32'),
                        help='Also pin files in these physical mod folders for Skyrim Autotest')
    args = parser.parse_args()
    if args.autotest_roots and not args.vr_receipt:
        parser.error('--autotest-roots requires --vr-receipt')
    result = check(args)
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print('Verified four first-person endpoints against their world models. Runtime view not sampled.')
