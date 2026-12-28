"""Replay ordered SKSE contact acknowledgments in MorphBench, without starting Skyrim."""
import argparse
from functools import partial
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src/components/contacts'))
from profiles import assets, indexes, require, SOURCE, stock


def update_bank(bank, expected, entry):
    """Admit a complete replacement or a sorted subset of the known layout."""
    changed = entry['changedSlots']
    updated = {r['slot']: r for r in entry['capsules']}
    require(changed and changed == sorted(set(changed)) and set(changed) <= expected,
            'Invalid changed slots')
    require(len(updated) == len(entry['capsules']), 'Repeated provider slots')
    if entry['application'] == 'full':
        require(set(updated) == expected, 'Incomplete full acknowledgment')
        bank.clear()
    else:
        require(entry['application'] == 'delta' and set(updated) == set(changed), 'Incomplete delta')
        require(set(bank) == expected, 'Missing base snapshot')
    bank.update(updated)


def pose_frames(bones):
    frames = {f["name"]: np.vstack([np.asarray(f["world"]).reshape(3, 4), [0, 0, 0, 1]])
              for f in bones}
    require(frames and len(frames) == len(bones) and all(np.isfinite(v).all() for v in frames.values()),
            "Repeated or invalid runtime frame")
    scales = {f['name']: f['scale'] for f in bones if 'scale' in f}
    require(not scales or (scales.keys() == frames.keys() and
            all(np.isfinite(s) and s > 0 for s in scales.values())), 'Invalid runtime scales')
    return frames, scales


def pose_coverage(bench, spec, entry, bank, nodes):
    """Replay runtime transforms by NIF palette and test the accepted provider bank."""
    from morphbench.colliders import Capsule
    frames, scales = pose_frames(entry['bones'])
    sliders = {m["name"]: m["value"] for m in entry["morphs"] if m["name"] in bench.morphs()}
    bench.set_sliders(sliders, replace=True)
    expected = {i for i, row in enumerate(spec["slots"]) if row}
    update_bank(bank, expected, entry)
    used = {name for row in spec["slots"] if row for name in row[1]}
    skin = {}
    for name in sorted(used):
        shape = bench.model.shape(name)
        palette = {k.split("/", 1)[1]: m for k, m in frames.items() if k.startswith(name + "/")}
        require(shape.pose_map(palette) is not None, "No complete runtime skin for " + name)
        skin[name] = shape.posed(bench.deformed(name), palette)
    gaps = {}
    for i in sorted(expected):
        row = bank[i]
        node = row["node"]
        expected_node = nodes["Nose" if i == 20 else spec["slots"][i][0]]
        require(node == expected_node, "Incorrect receiver")
        m = frames[node]
        g = row["geometry"]
        require(len(g) == 7 and np.isfinite(g).all() and g[6] > 0 and row["colliderIndex"] == 0x434C0000 + i, "Invalid ACK")
        # Legacy traces did not record the independent engine radius scale.
        r = (scales[node] if scales else float(np.linalg.norm(m[:3, 0]))) * g[6]
        require(r > 0 and (i != 20 or g[:3] == g[3:6]), "Invalid primitive")
        ends = [(m @ [*xyz, 1])[:3] for xyz in (g[:3], g[3:6])]
        cap = Capsule(node, i, *ends, r)
        coords = np.vstack([skin[k][list(indexes(span, len(skin[k])))] for k, span in spec["slots"][i][1].items()])
        gaps[i] = float(max(cap.distance_to(coords)))
    return dict(token=entry["token"], actor=entry["actor"], method=entry["application"], count=len(gaps),
                scaleSource='engine' if scales else 'estimated', update=len(entry['capsules']), maxGap=max(gaps.values()), gaps=gaps,
                latencyMs=(entry["acknowledgedUs"]-entry["capturedUs"])/1000)


def replay(args):
    sys.path.insert(0, str(args.morphbench))
    from morphbench import Config, MorphBench
    recipe = json.loads(SOURCE.read_bytes())
    plan = json.loads((args.plan / 'layout.json').read_bytes())
    skeleton = args.plan / 'Data' / stock.SKELETON_PATH
    require(plan['source'] == stock.pin(SOURCE)['sha256'] and
            plan['skeleton'] == stock.pin(skeleton)['sha256'], 'Plan inputs changed')
    args.out.mkdir(parents=True, exist_ok=False)
    cfg = Config(args.out / 'settings.json')
    cfg.set('pynifly', str(args.pynifly))
    sessions, results = {}, []
    windows = None
    if args.probes:
        from probe_windows import ContactWindows
        probes = json.loads(args.probes.read_bytes())
        require(isinstance(probes, list) and probes, 'No NPC probe intervals')
        windows = ContactWindows(max(p['hold'][1] for p in probes))
    elif args.player_reach:
        from probe_windows import ContactWindows
        managed, reference, touch, slot = args.player_reach
        run = Path(json.loads(Path(managed).read_bytes())['run'])
        require(args.trace.resolve() == (run / 'evidence/CLAWDistribution.log').resolve(),
                'Trace from a different player run')
        windows = ContactWindows(float('inf'))
    marker = 'CLAW posed VR ACK '
    with args.trace.open(encoding='utf-8', errors='replace') as stream:
        for line in stream:
            if marker not in line:
                if windows:
                    windows.consume(line)
                continue
            entry = json.loads(line.split(marker, 1)[1])
            require(entry['schema'] == 'claw-posed-vr-ack/1' and entry['model'] == plan['identity'],
                    'Mismatched snapshot')
            require([m['name'] for m in entry['morphs']] == recipe['morphs'], 'Morph order changed')
            key = ('player-' if entry['actor'] == 0x14 else 'world-') + ('female' if entry['female'] else 'male')
            tag = tuple(entry[k] for k in ('world', 'actor', 'generation', 'registration'))
            spec = recipe['profiles'][key]
            if tag not in sessions:
                base = assets(args.core, args.body, key)
                nif, tri = Path(str(base) + '_0.nif'), base.with_suffix('.tri')
                require(stock.pin(nif)['sha256'] == spec['nif'] and stock.pin(tri)['sha256'] == spec['tri'],
                        'Model changed')
                bench = MorphBench(cfg)
                bench.open(nif, tri, skeleton)
                bench.respect_file_visibility(True)
                sessions[tag] = (bench, {}, 0, key)
            bench, bank, previous, profile = sessions[tag]
            require(key == profile and entry['token'] > previous, 'Invalid actor sequence')
            require(entry['application'] == 'full' or
                    (entry['application'] == 'delta' and previous and previous == entry['previousToken']),
                    'Missing delta predecessor')
            times = [entry[k + 'Us'] for k in ('captured', 'computed', 'published', 'claimed', 'acknowledged')]
            require(times == sorted(times), 'Invalid chronology')
            result = pose_coverage(bench, spec, entry, bank, plan['nodes'])
            if windows:
                windows.acknowledged(entry, bank)
            results.append(dict(result, profile=key, registration=entry['registration'], generation=entry['generation']))
            sessions[tag] = (bench, bank, entry['token'], key)
    require(results, 'No VR acknowledgment in trace')
    report = dict(trace=stock.pin(args.trace), model=plan['identity'], results=results)
    if args.probes:
        report.update(probes=stock.pin(args.probes), contacts=[windows.check(p) for p in probes],
                      ignoredPostProbeTail=windows.ignored_tail)
    elif args.player_reach:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'vr-body'))
        from player_run import verify
        check = verify(Path(managed), json.loads(Path(reference).read_bytes()),
                       touch=json.loads(Path(touch).read_bytes()), guard_player=args.guard_player,
                       himbo_armor=args.himbo_armor, journal=args.journal,
                       reach_probe=partial(windows.check_player, int(slot)))
        require(all(r['scaleSource'] == 'engine' and r['profile'] == 'player-' + check['sex'] for r in results),
                'Expected a single player and observed scales')
        report['player'] = dict(run=run.name, sex=check['sex'], **check['touch'])
    stock.write_json(args.out / 'report.json', report)
    print(len(results), 'acknowledgments, maximum support gap', max(row['maxGap'] for row in results))
    require(all(row['maxGap'] <= 0.00005 for row in results), 'Contact coverage outside tolerance')
    if args.probes:
        confirmed = sum(c['confirmed'] for c in report['contacts'])
        print(confirmed, 'of', len(probes), 'held contacts confirmed')
        require(confirmed == len(probes), 'Unconfirmed contact or failed control, see report.json')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('core', 'body', 'plan', 'pynifly', 'morphbench', 'trace', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    controls = parser.add_mutually_exclusive_group()
    controls.add_argument('--probes', type=Path, help='Optional measured NPC contact windows (JSON)')
    controls.add_argument('--player-reach', nargs=4, metavar=('MANAGED', 'REFERENCE', 'PLAN', 'SLOT'),
                          help='Check a managed player reach test and its measured diagnostic slot')
    parser.add_argument('--guard-player', action='store_true', help='Require player checks in the reach scenario')
    parser.add_argument('--himbo-armor', action='store_true', help='Check the pinned male armor in the reach scene')
    parser.add_argument('--journal', action='store_true', help='Require a hidden and restored player before the reach')
    args = parser.parse_args()
    if (args.guard_player or args.himbo_armor or args.journal) and not args.player_reach:
        parser.error('Player checks require --player-reach')
    replay(args)
