"""Reject stale, split, hidden and look-alike player body captures."""
from copy import deepcopy
import unittest

from active_view import LEGACY_ALIAS, RIG, SE_READER, compare


def sample():
    names = ['body', 'claws', 'body_CLAWChest', 'eyes', 'head', 'mouth']
    body = dict(nif='mesh', visible=names[:3], hidden=names[3:], sizes={n: [15, 12] for n in names})
    pins = [dict(path=LEGACY_ALIAS, real='D:/player', sha256='mesh'),
            dict(path=RIG, real='D:/xp32', sha256='rig'), dict(path=SE_READER, absent=True)]
    report = dict(scope='nif-file', runtimeEvaluated=False, skeletonSha256='rig',
                  playerProfile=dict(sex='female', path=LEGACY_ALIAS, sha256='mesh'),
                  installedProfile=dict(vfs_pins=pins),
                  cases={f'female-{i}': dict(firstPerson=deepcopy(body)) for i in range(2)})
    files = [dict(pin, status='not-found' if 'absent' in pin else 'verified') for pin in pins]
    proof = dict(runId='owned', observation=dict(complete=True, files=files))
    game = dict(pid=100, birth=200)
    state = dict(id='owned', gameEdition='vr', game=game, ownedWorldGeneration=1,
                 vrSkseDispatch=dict(prelaunchVfs=proof))
    rows = [dict(name=n.upper(), appCulled=i >= 3, path=f'0.7.{i}', skinned=True,
                 vertexCount=15, triangleCount=12) for i, n in enumerate(names)]
    rows.append(dict(name='Equipment', path='0.2.0'))
    geo = dict(matches=rows, matchCount=len(rows), status='inventory', perspective='third-person',
               origin='engine_world')
    data = dict(available=True, ok=True, provider='autotest_geometry', geometry=geo, truncated=False,
                producerFrame=35, actor=dict(form=20, runtimeHandle=29), lifecycleEpoch=3,
                sample=dict(sequence=1, lifecycleEpoch=3), process=dict(pid=100, createdFileTime100ns=200))
    source = dict(game=game, epoch=3, worldGeneration=1, sequence=1)
    evidence = dict(game=game, runId='owned', gameEdition='vr', provider=dict(sample=source),
                    worldGeneration=1, scenarioSha256='scenario')
    step = dict(extension=dict(extension='autotest.geometry', operation='sample'), evidence=evidence, result=data)
    return report, state, step


class ActiveViewTests(unittest.TestCase):
    def test_view_control_keeps_the_same_operations_and_human_settings(self):
        from player_scene import scenario
        from player_run import verify_beast_view

        def sequence(mode):
            rows = scenario('male', beast_view=mode, camera_samples=True, sweep=True, vanilla=True)['steps']
            names = [r['name'] for r in rows]
            before = [s.removeprefix('camera before ') for s in names if s.startswith('camera before ')]
            self.assertEqual(len(before), 26)
            for name in before:
                i = names.index(name)
                self.assertEqual(names[i-2:i+2], ['heading ' + name, 'camera before ' + name,
                                                name, 'camera after ' + name])
            self.assertLess(names.index('camera after level-12'), names.index('timer confirmed'))
            replies = {s['name']: dict(called=True, returned=s['assert'][-1]['equals'])
                       for s in rows if s['name'].startswith('view ')}
            phases = verify_beast_view(rows, replies.get)
            self.assertEqual(phases['human-error'] == phases['GetBeastWeight'], mode == 'baseline')
            return [{k: v for k, v in s.items() if k != 'assert'} for s in rows]
        self.assertEqual(sequence(True), sequence('baseline'))

    def test_registration_distinguishes_initial_delay_from_rollback(self):
        from player_run import initial_contacts
        from player_scene import REGISTRATION_SAMPLES, scenario

        with self.assertRaisesRegex(ValueError, 'require Contacts'):
            scenario('male', registration=True)
        rows = scenario('male', True, registration=True)['steps']
        names = [s['name'] for s in rows]
        self.assertEqual(len(set(names)), len(rows))
        for i in range(REGISTRATION_SAMPLES):
            j = names.index(f'registration {i}')
            self.assertLess(j, names.index('forward-0'))
            self.assertTrue(rows[j-1]['guardWorld'] and rows[j-1]['poll'])
            self.assertEqual(rows[j-1]['name'], f'registration world {i}')
            self.assertNotIn('poll', rows[j])

        def read(name):
            status, count, gen = values[int(name.split()[-1])]
            return {'returned': f'sex=0|active=TRUE|generation={gen}|status={status}|ledger={count}'}
        valid = [(0, 0, 1), (1, 0, 2)] + [(4, 95, 2)] * (REGISTRATION_SAMPLES - 2)
        values = valid.copy()
        self.assertEqual(initial_contacts('male', 95, read)['firstComplete'], 3)
        for index, row in ((0, (5, 0, 1)), (1, (4, 62, 2)), (3, (1, 0, 2)), (-1, (4, 95, 3))):
            values = valid.copy()
            values[index] = row
            with self.assertRaises(ValueError):
                initial_contacts('male', 95, read)
        values = [(0, 0, 1)] * (REGISTRATION_SAMPLES - 1) + [(4, 95, 2)]
        with self.assertRaisesRegex(ValueError, 'settle'):
            initial_contacts('male', 95, read)

    def test_stock_profile_uses_original_family_and_shapes(self):
        from player_run import restoration
        from player_scene import RETURN_SAMPLES, scenario

        for sex, names in (
                ('male', [('MaleUnderwearBody:0', 1385, 2432), ('MaleUnderwear_1', 417, 516)]),
                ('female', [('FemaleUnderwearBody:0', 1353, 2412), ('FemaleUnderwear', 676, 688)])):
            body = scenario(sex, beast_view=True, vanilla=True)
            steps = {s['name']: s for s in body['steps']}
            self.assertNotIn('select female Nord', steps)
            self.assertIn({'path': 'returned', 'equals': f'CLAW.Vanilla{sex.title()}.Weight1'},
                          steps['family']['assert'])
            self.assertTrue({'view input cleared bodySize', 'view GetBeastWeight bodySize'} <= steps.keys())
            self.assertFalse({'ConfigureMorphFamily', 'Refresh', 'SetBodyMorph', 'ClearBodyMorph'}
                             & {s['args'].get('function') for s in steps.values()})
            reload = scenario(sex, contacts=True, reload='after', vanilla=True)
            recorded = {s['name']: s for s in reload['steps']}
            self.assertEqual(steps['family']['assert'], recorded['reloaded family']['assert'])
            self.assertIn('checkpoint input returned', recorded)
            self.assertNotIn('bind', recorded)
            shapes = [dict(name=n, vertexCount=v, triangleCount=t) for n, v, t in names]

            def snapshot(i):
                return dict(truncated=False, producerFrame=i, geometry=dict(status='inventory',
                            origin='engine_world', perspective='third-person', matches=deepcopy(shapes), matchCount=2))

            snapshots = [snapshot(i + 2) for i in range(RETURN_SAMPLES)]
            self.assertEqual(restoration(snapshot(1), snapshots, sex, vanilla=True)['firstMatch'], 1)
            for key, wrong in (('name', 'Body [Ovl0]'), ('triangleCount', 0)):
                bad = snapshot(1)
                bad['geometry']['matches'][0][key] = wrong
                with self.assertRaisesRegex(ValueError, 'Unknown vanilla body'):
                    restoration(bad, snapshots, sex, vanilla=True)
        with self.assertRaises(ValueError):
            scenario('male', vanilla=True, himbo_armor=True)

    def test_position_is_only_changed_once_in_a_guarded_new_world(self):
        from player_scene import REALM_SPOTS, scenario

        with self.assertRaises(ValueError):
            scenario('male', realm_spot='remote')
        scene = scenario('male', contacts=True, vanilla=True, realm_spot='remote', guard_player=True, journal='stress')
        moves = [s for s in scene['steps'] if s['args'].get('function') == 'SetPosition']
        self.assertEqual(len(moves), 1)
        self.assertEqual(moves[0]['args']['args'], list(REALM_SPOTS['remote']))
        self.assertNotIn('poll', moves[0])
        names = [s['name'] for s in scene['steps']]
        self.assertLess(names.index('landing Z'), names.index('ordinary-beast-form'))
        self.assertIn('guard contacts forward IsInCombat', names)

    def test_beast_view_reads_only_and_reverts_after_each_cycle(self):
        from player_scene import scenario
        from player_run import verify_beast_view
        for options in [{}, dict(contacts=True, reload='after'), dict(contacts=True, journal='stress'),
                        dict(sweep=True, view=(17., 24.))]:
            rows = scenario('male', beast_view=True, **options)['steps']
            self.assertEqual(len(rows), len({s['name'] for s in rows}))
            replies = {}
            for row in rows:
                args = row['args']
                if args.get('script') == 'VRIK':
                    self.assertEqual(args['function'], 'VrikGetSetting')
                    self.assertFalse(row.get('poll'))
                    self.assertTrue(row['name'].endswith(' ' + args['args'][0]))
                    replies[row['name']] = {c['path']: c['equals'] for c in row['assert']}
            phases = verify_beast_view(rows, replies.get)
            human, wolf = phases['human-error'], phases['GetBeastWeight']
            self.assertEqual(human['bodySize'], 1.)
            self.assertAlmostEqual(wolf['bodySize'], 1.1, places=6)
            self.assertEqual((human['lockHeightToBody'], wolf['lockHeightToBody']), (0., 0.))
            self.assertEqual((wolf['headInFrontDistance'], wolf['headAboveDistance']),
                             options.get('view', (12., 23.)))
            self.assertEqual(phases['input cleared'], human)
            for values in phases.values():
                self.assertEqual((values['vrScale'], values['playerHeight']), (70., 4.))
            if options.get('reload'):
                self.assertEqual(phases['first active 0'], wolf)
                self.assertEqual(phases['first bank restored'], human)
                self.assertEqual(phases['reloaded status'], human)
            if options.get('journal'):
                for i in range(1, 7):
                    prefix = '' if i == 1 else f'{i} '
                    self.assertEqual(phases[prefix + 'journal mesh during'], human)
                    self.assertEqual(phases[prefix + 'journal mesh after'], wolf)

    def test_beast_view_rejects_leaks_and_incomplete_readbacks(self):
        from player_scene import scenario
        from player_run import verify_beast_view
        rows = scenario('female', contacts=True, beast_view=True, journal=True)['steps']
        replies = {s['name']: {c['path']: c['equals'] for c in s['assert']}
                   for s in rows if s['name'].startswith('view ')}
        for label, value in [('journal mesh during bodySize', 1.1), ('journal mesh after lockHeightToBody', 1.),
                             ('input cleared headAboveDistance', 23.), ('GetBeastWeight playerHeight', 8.),
                             ('human-error bodySize', True)]:
            name = 'view ' + label
            for bad in [None, dict(called=False), dict(called=True, returned=value)]:
                with self.assertRaisesRegex(ValueError, 'Unexpected VRIK'):
                    verify_beast_view(rows, (replies | {name: bad}).get)
        with self.assertRaisesRegex(ValueError, 'Incomplete VRIK'):
            verify_beast_view([s for s in rows if not s['name'].startswith('view journal mesh during ')], replies.get)
        with self.assertRaisesRegex(ValueError, 'Duplicate VRIK'):
            verify_beast_view(rows + [next(s for s in rows if s['name'] in replies)], replies.get)

    def test_female_selection_only_in_a_separate_world_before_install(self):
        from player_scene import before_install, scenario
        source = before_install('female')['steps']
        self.assertEqual(source[-1]['name'], 'save_game')
        self.assertEqual([r['args']['request']['action'] for r in source if r['tool'] == 'platform'],
                         ['set-sex', 'save_game'])
        self.assertFalse(any(r['args'].get('script', '').startswith('CLAW') for r in source))
        pin = dict(saveStem='fresh', essSha256='a'*64, skseSha256='b'*64)
        opts = dict(contacts=True, vanilla=True, beast_view=True, reload='preinstall',
                    guard_player=True, journal='stress', fixture=pin, registration=True)
        trial = scenario('female', **opts)
        self.assertEqual(trial['fixture'], pin)
        steps = {row['name']: row for row in trial['steps']}
        self.assertNotIn('select female Nord', steps)
        self.assertIn({'path': 'returned', 'equals': 1}, steps['selected sex']['assert'])
        self.assertIn({'path': 'returned', 'equals': 0.0}, steps['checkpoint input returned']['assert'])
        self.assertIn('6 journal entered', steps)
        self.assertFalse({'ConfigureMorphFamily', 'Refresh', 'SetBodyMorph', 'ClearBodyMorph'}
                         & {s['args'].get('function') for s in steps.values()})
        for extra in (dict(guard_player=False), dict(fixture=None), dict(vanilla=False)):
            with self.assertRaises(ValueError):
                scenario('female', **(opts | extra))

    def test_save_only_after_guarded_human_readbacks_in_an_open_journal(self):
        from player_run import saved_calibration
        from player_scene import scenario
        opts = dict(journal='save-vrik', contacts=True, beast_view=True, guard_player=True)
        for bad in (dict(guard_player=False), dict(beast_view='baseline'), dict(contacts=False)):
            with self.assertRaises(ValueError):
                scenario('male', **(opts | bad))
        rows = scenario('male', **opts)['steps']
        save, = [i for i, row in enumerate(rows) if row['args'].get('function') == 'VrikSaveSettings']
        self.assertTrue(all(row['name'].startswith('view journal mesh during ') and row.get('assert')
                            for row in rows[save - 6:save]))
        self.assertFalse(rows[save].get('poll'))
        self.assertEqual(rows[save + 1]['name'], 'journal pre-close')
        for mode in (False, True, 'stress'):
            other = scenario('male', **(opts | dict(journal=mode)))['steps']
            self.assertFalse(any(r['args'].get('function') == 'VrikSaveSettings' for r in other))
        human = dict(bodySize=1., lockHeightToBody=0., headInFrontDistance=10., headAboveDistance=13.,
                     playerHeight=4., vrScale=70.)
        stock = b'# comment\nbodySize = 1\nheadInFrontDistance=10\nheadAboveDistance=13\nplayerHeight=4\nvrScale=70\n'
        self.assertEqual(saved_calibration(stock, human)['bodySize'], 1)
        for bad in (stock + b'lockHeightToBody=1', stock + b'BODYSIZE=1', stock.replace(b'10', b'16'),
                    stock.replace(b'vrScale', b'missing'), stock.replace(b'= 1', b'= nan')):
            with self.assertRaises(ValueError):
                saved_calibration(bad, human)

    def test_preinstall_sweep_with_body_alone_requires_no_reader_or_contact_calls(self):
        from player_scene import scenario
        pin = dict(saveStem='nord', essSha256='a'*64, skseSha256='b'*64)
        opts = dict(fixture=pin, reload='preinstall', vanilla=True, sweep=True, camera_samples='chest',
                    guard_player=True, beast_view=True)
        case = scenario('female', **opts)
        names = {s['name'] for s in case['steps']}
        self.assertTrue({'reloaded status', 'checkpoint input returned', 'camera after feet-10'} <= names)
        self.assertFalse(any(s['args'].get('script') == 'CLAWContactReadback' for s in case['steps']))
        self.assertNotIn('select female Nord', names)
        for invalid in (dict(reload='after'), dict(contacts=True, reload='before'), dict(registration=True)):
            with self.assertRaises(ValueError):
                scenario('female', **(opts | invalid))

    def test_p1_diagnostic_extends_only_exact_node_queries(self):
        from player_scene import P1_CONTEXT, P1_NODES, scenario
        opts = dict(sweep=True, camera_samples='chest')
        original = scenario('female', **opts)['steps']
        extended = scenario('female', **opts, chest_ancestry=True)['steps']
        inventories = 0
        for before, after in zip(original, extended, strict=True):
            selection = after['args'].get('request', {}).get('selection', {})
            if 'nodes' in selection:
                inventories += 1
                self.assertEqual(len(set(selection['nodes'])), len(selection['nodes']))
                self.assertLessEqual(len(selection['nodes']), 32)
                self.assertTrue(set(P1_NODES + P1_CONTEXT) <= set(selection['nodes']))
                prior = before['args']['request']['selection']['nodes']
                self.assertTrue(set(prior) <= set(selection['nodes']))
                selection['nodes'] = prior
            self.assertEqual(before, after)
        self.assertEqual(inventories, 90)
        with self.assertRaises(ValueError):
            scenario('male', **opts, chest_ancestry=True)
        with self.assertRaises(ValueError):
            scenario('female', chest_ancestry=True)

    def test_missing_weighted_slot_excludes_every_incident_triangle(self):
        from types import SimpleNamespace
        from camera_skin import coverage
        palette = ['neck', 'unused', 'P1']
        weights = {'neck': {0: 1, 1: 1, 2: 1, 3: .999}, 'unused': {}, 'P1': {3: .001}}
        shape = SimpleNamespace(vertex_count=4, tris=[[0, 1, 2], [1, 2, 3]],
                                bone=lambda key: SimpleNamespace(weights=weights[key]))
        result = coverage(shape, palette, [1, 2], [{'neck'}, {'neck', 'P1'}])
        self.assertEqual((result['completeVertices'], result['completeTriangles']), (3, 1))
        self.assertEqual(result['missingSlots'][1], dict(index=2, name='P1', vertices=1, inventoriesWithNode=1))
        self.assertEqual(coverage(shape, palette, [1], [{'neck'}])['completeTriangles'], 2)

    def test_ancestry_tracks_paths_and_rejects_mixed_inventories(self):
        from camera_skin import ancestry
        data = sample()[2]['result']
        world = dict(translation=[0, 0, 0], scale=1, rotation=[[1, 0, 0], [0, 1, 0], [0, 0, 1]])
        node = dict(name='NPC Spine2 [Spn2]', path='0.1', parent=None, world=world)
        data['geometry']['nodes'] = [node]
        next_frame = deepcopy(data)
        next_frame['producerFrame'] += 1
        next_frame['geometry']['nodes'][0]['path'] = '0.2'
        rows = [('first', data), ('second', next_frame)]
        self.assertEqual([r['count'] for r in ancestry(rows)['history']], [1, 1])
        for change in (dict(lifecycleEpoch=4), dict(actor=dict(form=20, runtimeHandle=31)),
                       dict(truncated=True), dict(producerFrame=data['producerFrame'])):
            with self.assertRaises(ValueError):
                ancestry([rows[0], ('second', next_frame | change)])
        next_frame['geometry']['nodes'].append(node)
        with self.assertRaises(ValueError):
            ancestry(rows)

    def test_journal_requires_a_fresh_write_inside_the_observed_interval(self):
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from player_run import journal_ini
        with TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / 'evidence').mkdir()
            ini = run / 'evidence/output-000-vrik.ini'
            ini.write_bytes(b'vrScale=70')
            for step in (9, 11):
                path = run / f'step-{step:03}.json'
                path.touch()
                os.utime(path, (step, step))
            os.utime(ini, (10, 10))
            self.assertEqual(journal_ini(run, 10), b'vrScale=70')
            for stale in (8, 9, 11, 12):
                os.utime(ini, (stale, stale))
                with self.assertRaisesRegex(ValueError, 'outside'):
                    journal_ini(run, 10)

    def test_journal_requires_a_real_hide_and_new_contact_bank(self):
        from player_scene import scenario
        from player_run import verify_journal
        for kwargs in ({}, dict(contacts=True, reload='after'), dict(contacts=True, sweep=True)):
            with self.assertRaises(ValueError):
                scenario('male', journal=True, **kwargs)
        rows = scenario('male', True, journal=True, guard_player=True)['steps']
        self.assertEqual([r['args']['action'] for r in rows if r['tool'] == 'menu'],
                         ['list', 'open', 'list', 'list', 'list', 'close', 'list', 'list'])
        for action, transition, read, menu in [('open', 'entered', 'during', 'Journal Menu'),
                                                ('close', 'returned', 'after', 'HUD Menu')]:
            index = next(i for i, row in enumerate(rows) if row['name'] == 'journal ' + action)
            edge, probe = rows[index + 1:index + 3]
            self.assertEqual(edge['name'], 'journal ' + transition)
            self.assertIs(edge['poll'], True)
            self.assertIn({'path': 'openMenus', 'equals': [menu]}, edge['assert'])
            self.assertEqual(probe['name'], 'journal bank ' + read)
            self.assertEqual(probe['args']['timeoutMs'], 12000)
            self.assertFalse(probe.get('poll'))
        self.assertEqual([r for r in rows if not r['name'].startswith('journal ')],
                         scenario('male', True, guard_player=True)['steps'])
        replies = {}
        for phase in ('before', 'entered', 'during', 'pre-close', 'returned', 'after'):
            menu = 'Journal Menu' if phase in ('entered', 'during', 'pre-close') else 'HUD Menu'
            replies['journal ' + phase] = dict(openMenus=[menu], messageBoxOpen=False)
        for action in ('open', 'close'):
            replies['journal ' + action] = dict(queued=True, action=action, name='Journal Menu')
        for name in ('absent', 'closed'):
            replies['journal ' + name] = dict(returned=False)
        for phase, gen, status, ledger in [('before', 6, 4, 95), ('during', 7, 7, 0), ('after', 8, 4, 95)]:
            replies['journal bank ' + phase] = dict(
                returned=f'sex=0|active=TRUE|generation={gen}|status={status}|ledger={ledger}')
        for frame, label in enumerate(['forward-22', 'journal mesh before', 'journal mesh during', 'journal mesh after']):
            shape = dict(name='BODY', vertexCount=2, triangleCount=1, appCulled=frame == 2)
            replies[label] = dict(actor=20, lifecycleEpoch=1, producerFrame=frame + 1, truncated=False,
                sample=dict(sequence=frame), geometry=dict(status='inventory', perspective='third-person',
                    origin='engine_world', matchCount=1, matches=[shape]))

        def check(data):
            return verify_journal('male', 95, data.get, data.get, 8)

        self.assertEqual(check(replies)['frames'], [2, 3, 4])
        stress = scenario('male', True, journal='stress', guard_player=True)['steps']
        self.assertEqual(len(stress), len(rows) + 5 * 16)
        self.assertEqual(len(stress), len({r['name'] for r in stress}))
        self.assertEqual([r['args']['args'][-1] for r in stress if r['name'].endswith('journal bank before')],
                         [0.3, 0.11, 0.47, 0.22, 0.66, 0.91])
        repeated = deepcopy(replies)
        for i in range(1, 6):
            for key, reply in replies.items():
                if not key.startswith('journal '):
                    continue
                item = deepcopy(reply)
                if 'producerFrame' in item:
                    item['producerFrame'] += i * 3
                    item['sample']['sequence'] += i * 3
                if 'bank' in key:
                    for gen in (8, 7, 6):
                        item['returned'] = item['returned'].replace(f'generation={gen}|', f'generation={gen+2*i}|')
                repeated[f'{i+1} {key}'] = item

        def run_series():
            return verify_journal('male', 95, repeated.get, repeated.get, 18, 'stress')

        self.assertEqual(run_series()['cycles'][-1]['frames'], [17, 18, 19])
        repeated['2 journal bank before'] = replies['journal bank before']
        with self.assertRaisesRegex(ValueError, 'between cycles'):
            run_series()
        for label, change in [('during', dict(openMenus=['HUD Menu'])), ('after', dict(messageBoxOpen=True)),
                              ('bank after', replies['journal bank during']), ('bank during', replies['journal bank before']),
                              ('mesh during', dict(geometry=replies['forward-22']['geometry'])),
                              ('mesh after', dict(actor=22)), ('mesh after', dict(producerFrame=3))]:
            bad = deepcopy(replies)
            bad['journal ' + label].update(change)
            with self.assertRaises(ValueError):
                check(bad)

    def test_optional_player_checks_leave_historical_holds_intact(self):
        from player_scene import scenario
        from player_run import check_player_state
        for options in [dict(sweep=True), dict(reload='after'), dict(contacts=False)]:
            cfg = dict(contacts=True) | options
            trial = scenario('female', guard_player=True, **cfg)
            rows = trial['steps']
            self.assertEqual(len(rows), len({s['name'] for s in rows}))
            self.assertEqual([s for s in rows if not s['name'].startswith('guard ')],
                             scenario('female', **cfg)['steps'])
            names = [s['name'] for s in rows]
            self.assertIn('guard timer confirmed health', names)
            for name in names:
                if name.startswith('guard ') and name.endswith(' world'):
                    self.assertTrue(rows[names.index(name)]['guardWorld'])
        fixture = {'world': dict(playerLoaded=True, cell={'editorId': 'RealmLorkhan'}),
                   'health': dict(returned=95.), 'IsInCombat': dict(returned=False), 'IsDead': dict(returned=False)}
        def verify(sample):
            return check_player_state(['guard hold health'], lambda k: sample[k.split()[-1]])
        self.assertEqual(verify(fixture), {'samples': 1, 'minHealth': 95.})
        for key, value in [('IsInCombat', True), ('IsDead', True), ('health', float('nan')),
                           ('health', True), ('health', 0), ('health', -7)]:
            with self.assertRaises(ValueError):
                verify(fixture | {key: dict(returned=value)})
        with self.assertRaises(ValueError):
            verify(fixture | {'world': dict(playerLoaded=True, cell={'editorId': 'VRPlayroom01'})})

    def test_himbo_armor_requires_both_files_and_the_same_mesh_after_return(self):
        from player_scene import HIMBO_ARMOR, HIMBO_POINTS, RETURN_SAMPLES, scenario
        from player_run import armor_topology
        with self.assertRaises(ValueError):
            scenario('female', himbo_armor=True)
        labels = [s['name'] for s in scenario('male', himbo_armor=True)['steps']]
        pins = [dict(path=f'meshes/actors/character/character assets/malebody_{i}.nif', sha256=h)
                for i, h in enumerate(['4f72e36d456ff60fccc5bd99612dd28dd4bfc017d49276952caf6b458bc8f5bb',
                                       '12cbb4624f74f1d7182545d4bb7d9dc3dc1c2e4218df02e5254925b410fd060d'])]
        data = {}
        for i, key in enumerate(('human meshes', f'return-{RETURN_SAMPLES - 1}')):
            self.assertEqual(labels[labels.index(key) + 1], 'armor ' + key)
            mesh = dict(name=HIMBO_ARMOR, path=f'0.{4-i}', vertexCount=14597, triangleCount=28346,
                        skinned=True, dynamic=False)
            data[key] = dict(producerFrame=10*i, geometry=dict(matches=[mesh.copy()]))
            topology = dict(triangleCount=28346, directFNV64=None, mappedFNV64='eab7df6f56b4d3ce')
            g = dict(status='available', topologyStatus='available', matchCount=1, matches=[mesh], topology=topology,
                     origin='engine_world', perspective='third-person', vertexStatus='available', vertexSamples=3,
                     vertices=[dict(index=k, cpuPosition=v) for k, v in HIMBO_POINTS.items()])
            data['armor ' + key] = dict(producerFrame=10*i+1, truncated=False, geometry=g)
        self.assertEqual(armor_topology(data.get, pins), 'eab7df6f56b4d3ce')
        with self.assertRaises(ValueError):
            armor_topology(data.get, pins[:1])
        for key in ('armor human meshes', f'armor return-{RETURN_SAMPLES - 1}'):
            for field in ('name', 'path', 'vertexCount', 'triangleCount', 'topology', 'vertex'):
                bad = deepcopy(data)
                g = bad[key]['geometry']
                if field == 'topology':
                    g['topology']['mappedFNV64'] = 'changed'
                elif field == 'vertex':
                    g['vertices'][0]['cpuPosition'] = [0., 0., 0.]
                else:
                    g['matches'][0][field] = 'other'
                with self.assertRaises(ValueError):
                    armor_topology(bad.get, pins)

    def test_timed_directional_sweep_keeps_both_hands_and_the_return_check(self):
        from gaze_sweep import pose
        from player_scene import scenario
        trial = scenario('female', True, sweep=True)
        rows = {s['name']: s for s in trial['steps']}
        self.assertEqual(len(rows), len(trial['steps']))
        hands = rows['gaze 0']['args']['frame']
        for key, direction in [('up', (-35, 0)), ('left', (0, 55)), ('right', (0, -55)),
                               ('deep', (60, 0)), ('feet', (75, 0))]:
            frame = rows['gaze ' + key]['args']['frame']
            for side in ('left', 'right'):
                self.assertEqual(frame[side], hands[side])
            m = frame['hmd']['matrix']
            pose({'hmdTrackingMatrix': [m[i:i+4] for i in (0, 4, 8)]}, direction, (0, 1.65, 0))
            self.assertIn(key + '-devices-22', rows)
        self.assertLess(list(rows).index('feet-22'), list(rows).index('gaze 0'))
        self.assertLess(list(rows).index('level-19'), list(rows).index('Nord restored'))
        for bad in (dict(reload='before'), dict(touch={'positions': [[0, 1, 0]]})):
            with self.assertRaises(ValueError):
                scenario('male', True, sweep=True, **bad)
    def test_sweep_verifies_camera_distances_without_writing_to_vrik(self):
        from player_scene import scenario
        case = scenario('male', sweep=True, view=[16., 23.])
        reads = [s for s in case['steps'] if s['args'].get('script') == 'VRIK']
        self.assertEqual([s['name'] for s in reads], [
            f'{phase} head{key}Distance' for phase in ('before', 'active', 'after') for key in ('InFront', 'Above')])
        self.assertTrue(all(s['args']['function'] == 'VrikGetSetting' for s in reads))
        for sweep, view in ((False, [16., 23.]), (True, [float('nan'), 23.]), (True, [16.])):
            with self.assertRaises(ValueError):
                scenario('male', sweep=sweep, view=view)

    def test_turn_rejects_a_temporary_displacement_even_if_the_camera_returns(self):
        from player_run import check_stationary
        start = [5578.376464844, -17423.75390625, 4506.60693359]
        check_stationary([start, [5578.376953125, *start[1:]], start])
        for x in (start[0] + 10.86, float('nan')):
            with self.assertRaisesRegex(ValueError, 'Actor moved'):
                check_stationary([start, [x, *start[1:]], start])

    def test_driver_renewal_is_for_the_same_owned_command(self):
        from player_run import check_driver
        owner = 'a' * 32
        first = dict(version=2, owner=owner, command='b'*32, sequence=50, publishedTickMs=2000, expiresTickMs=7000)
        sent = dict(published=True, controlsNeutral=True, publication=first)
        current = dict(first, sequence=51, publishedTickMs=2078, expiresTickMs=7078)
        ack = dict(controlsNeutral=True, acknowledgedByDriver=True, expired=False, protocolVersion=2,
                   rolesUpdated=7, errorRoles=0, command=first['command'], sequence=51, publication=current,
                   acknowledgedTickMs=2093, observedTickMs=2171)

        def verify(**change):
            check_driver({'turn': sent, 'ack': ack | change}.__getitem__, 'turn', 'ack', owner)

        verify()
        verify(sequence=50, publication=first)
        for wrong in (dict(expired=True), dict(acknowledgedByDriver=False), dict(sequence=50),
                      dict(sequence=49, publication=dict(current, sequence=49)),
                      dict(sequence=50, publication=dict(current, sequence=50)),
                      dict(publication=dict(current, owner='c'*32)), dict(observedTickMs=7078),
                      dict(acknowledgedTickMs=2077), dict(publication=dict(current, publishedTickMs=1999)),
                      dict(command='d'*32, publication=dict(current, command='d'*32))):
            with self.assertRaises(ValueError):
                verify(**wrong)

    def test_touch_is_bound_to_the_player_session_and_observer(self):
        from active_view import player_observation
        _, state, row = sample()
        with self.assertRaises(ValueError):
            player_observation(state, row, provider='cbpc')
        row['extension']['extension'] = 'autotest.cbpc'
        row['result']['provider'] = 'autotest_cbpc'
        row['result'].pop('truncated')
        self.assertIs(player_observation(state, row, provider='cbpc'), row['result'])
        with self.assertRaises(ValueError):
            player_observation(state, row)
        state['ownedWorldGeneration'] += 1
        with self.assertRaises(ValueError):
            player_observation(state, row, provider='cbpc')

    def test_reach_brackets_each_hold_and_resets_both_hands(self):
        from player_scene import scenario
        from player_run import tracked_pose
        far, near = [.6, 1.4, -.3], [.1, 1.2, -.2]
        touch = dict(positions=[far, near, far, near, far], receiver='CLAWContactChestReceiver')
        for bad in (dict(positions=[far]), dict(positions=[near] * 5), dict(sampleAfterMove=1),
                    dict(receiver='hand'), dict(positions=[[0, 0, float('inf')]])):
            with self.assertRaises(ValueError):
                scenario('female', True, touch=touch | bad)
        for contacts, reload in ((False, False), (True, 'after')):
            with self.assertRaises(ValueError):
                scenario('female', contacts, reload, touch=touch)
        scene = scenario('female', True, touch=touch)
        self.assertIn(touch['receiver'], scene['name'])
        extra = scenario('female', True, touch=touch | dict(sampleAfterMove=True))
        for version in ('1.0.0', '1.1.1'):
            versioned = scenario('female', True, touch=touch | dict(sampleAfterMove=True, observerVersion=version))
            calls = [s['args']['version'] for s in versioned['steps'] if s['args'].get('extension') == 'autotest.cbpc']
            self.assertEqual(calls, [version] * 11)
        with self.assertRaises(ValueError):
            scenario('female', True, touch=touch | dict(observerVersion='1.1.2'))
        self.assertEqual([s for s in extra['steps'] if not s['name'].endswith(' transition')], scene['steps'])
        self.assertEqual([s['name'] for s in extra['steps'] if s['name'].endswith(' transition')],
                         [f'touch {i} transition' for i in range(5)])
        self.assertNotEqual(scene, scenario('female', True, touch=dict(touch, receiver='CLAWContactSpineReceiver')))
        rows = {s['name']: s['args'] for s in scene['steps']}
        self.assertEqual(len(rows), len(scene['steps']))
        for key in ('left', 'right', 'hmd'):
            self.assertEqual(rows['release hands move']['frame'][key], rows['gaze 0']['frame'][key])
        for i, xyz in enumerate(touch['positions']):
            pose = rows[f'touch {i} move']['frame']
            self.assertEqual(pose['right']['matrix'][3::4], xyz)
            self.assertEqual(rows[f'touch {i} report']['request'], dict(targetFormId=20))
        observed = deepcopy(pose)
        for key in ('left', 'right', 'hmd'):
            observed[key].update(available=True, valid=True, connected=True)
        tracked_pose(pose, observed)
        for key in ('left', 'right', 'hmd'):
            bad = deepcopy(observed)
            bad[key]['matrix'][3] += .05
            with self.assertRaises(ValueError):
                tracked_pose(pose, bad)
        observed['right']['controller']['pressed'] = 1
        with self.assertRaises(ValueError):
            tracked_pose(pose, observed)

    def test_reach_in_a_fresh_process_uses_the_saved_human_without_reseeding(self):
        from player_scene import scenario
        pin = dict(saveStem='Autotest_claw_nord', essSha256='a'*64, skseSha256='b'*64)
        far, near = [.6, 1.4, -.3], [.1, 1.2, -.2]
        plan = dict(positions=[far, near, far, near, far], receiver='CLAWContactChestReceiver',
                    sampleAfterMove=True)
        for sex in ('female', 'male'):
            fresh = scenario(sex, True, touch=plan)['steps']
            start = next(i for i, s in enumerate(fresh) if s['name'] == 'arm player')
            for timing in ('before', 'after'):
                loaded = scenario(sex, True, timing, pin, touch=plan)
                self.assertEqual(loaded['fixture'], pin)
                self.assertNotIn('startMode', loaded)
                steps = loaded['steps']
                names = [s['name'] for s in steps]
                self.assertLess(names.index('reloaded human bank'), names.index('contacts forward'))
                self.assertEqual(steps[names.index('arm player'):], fresh[start:])
                self.assertFalse({'save_game', 'load_game', 'input', 'refresh', 'bind'} & set(names))
                with self.assertRaises(ValueError):
                    scenario(sex, True, timing, touch=plan)
                with self.assertRaises(ValueError):
                    scenario(sex, False, timing, pin, touch=plan)

    def test_reject_consistent_geometry_from_the_world_before_load(self):
        report, state, step = sample()
        state['ownedWorldGeneration'] = 2
        with self.assertRaisesRegex(ValueError, 'Stale'):
            compare(report, state, [step])

    def test_non_pose_observations_belong_to_the_same_world(self):
        from player_run import player_records
        _, state, step = sample()
        for name in ('human meshes', 'mesh fur_arms', 'return-23'):
            with self.subTest(name=name):
                records = [(name, {}, step)]
                self.assertIs(player_records(state, records)[name], step)
                previous = deepcopy(step)
                previous['evidence']['worldGeneration'] = 0
                previous['evidence']['provider']['sample']['worldGeneration'] = 0
                with self.assertRaisesRegex(ValueError, 'Stale'):
                    player_records(state, [(name, {}, previous)])
                with self.assertRaisesRegex(ValueError, 'Duplicate'):
                    player_records(state, records * 2)

    def test_long_reload_exercises_both_wands_only_after_the_human_check(self):
        from player_scene import scenario
        from player_run import tracked_pose
        for options in ({}, dict(reload='before'), dict(reload='after', fixture=dict(
                saveStem='Save', essSha256='a' * 64, skseSha256='b' * 64))):
            with self.assertRaisesRegex(ValueError, 'Hand movement'):
                scenario('female', contacts=True, move_hands=True, **options)
        rows = scenario('male', contacts=True, reload='after', guard_player=True, move_hands=True)['steps']
        names = [row['name'] for row in rows]
        order = ['reloaded human bank', 'gaze hands out', 'hands out observed', 'gaze hands back',
                 'hands back observed', 'human meshes', 'ordinary-beast-form']
        indices = [names.index(n) for n in order]
        self.assertEqual(indices, sorted(indices))
        poses = [row['args']['frame'] for row in rows if row['name'].startswith('gaze ')]
        self.assertEqual([p['seq'] for p in poses], [1, 2, 3, 4])
        outside, neutral, _, level = poses
        self.assertEqual(outside['hmd'], neutral['hmd'])
        for k, sign in (('left', -1), ('right', 1)):
            self.assertAlmostEqual(outside[k]['matrix'][3] - neutral[k]['matrix'][3], sign * .15)
            self.assertEqual(neutral[k], level[k])
        observed = deepcopy(outside)
        for k in ('left', 'right', 'hmd'):
            observed[k].update(available=True, valid=True, connected=True)
        tracked_pose(outside, observed)
        with self.assertRaises(ValueError):
            tracked_pose(neutral, observed)
        observed['left']['valid'] = False
        with self.assertRaises(ValueError):
            tracked_pose(outside, observed)

    def test_checkpoint_is_explicit_and_never_reuses_a_world_sample(self):
        from player_scene import scenario
        with self.assertRaises(ValueError):
            scenario('female', reload=True)
        for sex in ('male', 'female'):
            steps = scenario(sex, contacts=True, reload=True)['steps']
            names = [s['name'] for s in steps]
            self.assertEqual(len(set(names)), len(steps))
            operations = [s['args']['request'] for s in steps if s['tool'] == 'platform']
            self.assertEqual(operations, [dict(action=op, saveTag='claw-nord', scope='owned-disposable-profile')
                                          for op in ('save_game', 'load_game')])
            self.assertEqual({s['args']['function'] for s in steps if s['tool'] == 'papyrus' and s.get('poll')},
                             {'GetRace', 'GetStatus'})
            window = steps[names.index('first contact window')]
            self.assertTrue(window['guardWorld'] and window['poll'])
            for i in range(3):
                guard = steps[names.index(f'first bank {i}') - 1]
                self.assertTrue(guard['poll'] and guard['guardWorld'])
                self.assertEqual(guard['args']['function'], 'GetStatus')
            indexes = [names.index(n) for n in ('first bank restored', 'first expiry', 'save_game',
                       'checkpoint input absent', 'load_game', 'checkpoint input returned',
                       'reloaded human bank', 'human meshes', 'ordinary-beast-form', 'contacts restored')]
            self.assertEqual(indexes, sorted(indexes))
            self.assertFalse(any(s['tool'] == 'test-extension' for s in steps[:names.index('load_game')]))
            early = [s['name'] for s in scenario(sex, contacts=True, reload='before')['steps']]
            self.assertNotIn('first ordinary-beast-form', early)
            self.assertLess(early.index('fresh human bank'), early.index('save_game'))
            self.assertLess(early.index('reloaded human bank'), early.index('ordinary-beast-form'))

    def test_reload_requires_the_pair_the_new_world_and_a_dormant_human(self):
        from player_run import verify_reload
        base = 'sex=1|active=TRUE|generation=5|ledger=108|status='
        cell = {'editorId': 'RealmLorkhan'}
        data = {name: {'returned': value} for name, value in {
            'source': .25, 'checkpoint input absent': 0., 'checkpoint input returned': .25,
            'first morph': .5, 'first applied': .5,
            'first bank restored': base.replace('generation=5', 'generation=7') + '10',
            'reloaded human bank': base.replace('generation=5', 'generation=9') + '10',
            **{f'first bank {i}': base + '4' for i in range(3)}
        }.items()}
        data['save_game'] = dict(save=dict(completed=True, ownedByAttempt=True, stem='pair', cell=cell,
                                           essSha256='a'*64, skseSha256='b'*64))
        data['load_game'] = dict(lifecycle=dict(worldReady=True, pidChanged=False, generationChanged=True,
                                                oldReferenceTagsInvalidated=True, worldGeneration=2, destinationCell=cell))
        next_bank = {'generation': 9}
        result = dict(morph=.5, rig={'leases': 2}, contacts=dict(beast=[next_bank]))
        pair = dict(ess=dict(sha256='a'*64), skse=dict(sha256='b'*64))
        intent = dict(acknowledged=True, saveTag='claw-nord', stem='pair', game=1, files=pair)
        original = dict(stem='pair', sourceGame=1, sourceWorldGeneration=1, files=pair)
        events = [dict(seq=i, topic='lifecycle', data=dict(event=name))
                  for i, name in [(78, 'preLoadGame'), (93, 'postLoadGame')]]
        transition = dict(completed=True, saveTag='claw-nord', worldGeneration=2, loadIntent=intent,
                          beforeGame=1, afterGame=1, events=events)
        state = dict(game=1, ownedSaves={'claw-nord': original}, ownedLoadTransition=transition)

        def control():
            return verify_reload(data.__getitem__, 'female', 108, result, 2, state)

        self.assertTrue(control()['before']['reserved'])
        fresh = deepcopy(data)
        empty = base.replace('ledger=108', 'ledger=0') + '0'
        fresh['fresh human bank'] = dict(returned=empty)
        active = empty.replace('generation=5', 'generation=8')
        fresh['reloaded human bank'] = dict(returned=active)
        once = dict(result, rig={'leases': 1})

        def first():
            return verify_reload(fresh.__getitem__, 'female', 108, once, 2, state, fresh=True)

        self.assertEqual(first()['fresh']['ledger'], 0)
        for bad in (empty, active.replace('TRUE', 'False'), active.replace('ledger=0', 'ledger=1'),
                    active.replace('status=0', 'status=6')):
            fresh['reloaded human bank']['returned'] = bad
            with self.assertRaises(ValueError):
                first()
        for row, key, bad in [(data['save_game']['save'], 'skseSha256', ''),
                              (data['save_game']['save'], 'essSha256', 'f'*64),
                              (intent, 'files', dict(pair, skse=dict(sha256='c'*64))),
                              (intent, 'game', 2), (intent, 'acknowledged', False),
                              (transition, 'beforeGame', 2), (transition, 'afterGame', 2),
                              (transition, 'events', events[1:]), (transition, 'events', events * 2),
                              (transition, 'events', events[::-1]), (events[0], 'seq', 93),
                              (events[1], 'topic', 'other'), (events[1]['data'], 'event', 'newGame'),
                              (original, 'sourceWorldGeneration', 2), (original, 'stem', 'other'),
                              (data['load_game']['lifecycle'], 'worldGeneration', 1),
                              (data['load_game']['lifecycle'], 'pidChanged', True),
                              (data['checkpoint input returned'], 'returned', 0.),
                              (next_bank, 'generation', 7),
                              (data['reloaded human bank'], 'returned', data['first bank restored']['returned']),
                              (data['reloaded human bank'], 'returned', base.replace('ledger=108', 'ledger=0') + '2'),
                              (data['reloaded human bank'], 'returned', base + '4')]:
            old = row[key]
            row[key] = bad
            with self.assertRaises(ValueError):
                control()
            row[key] = old

    def test_previous_build_fixture_cannot_reseed_the_morph_or_rebind_the_player(self):
        from player_scene import scenario
        from player_run import verify_fixture
        pin = dict(saveStem='Autotest_old_claw_nord', essSha256='a'*64, skseSha256='b'*64)
        spec = scenario('female', True, 'before', pin)
        self.assertEqual(spec['fixture'], pin)
        self.assertNotIn('startMode', spec)
        calls = [row['args'].get('function') for row in spec['steps']]
        for setter in ('SetBodyMorph', 'ConfigureMorphFamily', 'Refresh'):
            self.assertNotIn(setter, calls)
        self.assertEqual(calls.count('Cast'), 1)
        self.assertFalse(any(row['name'] in ('save_game', 'load_game') for row in spec['steps']))
        self.assertIn('checkpoint input returned', [row['name'] for row in spec['steps']])
        for bad in (dict(pin, saveStem='../old'), dict(pin, essSha256='a'), dict(pin, skseSha256='')):
            with self.assertRaises(ValueError):
                scenario('female', True, 'before', bad)
        with self.assertRaises(ValueError):
            scenario('female', True, False, pin)
        events = [dict(topic='lifecycle', data={'event': v}, seq=i)
                  for i, v in enumerate(['preLoadGame', 'postLoadGame'], 2)]
        transition = dict(mode='fixture', beforeGame=3, afterGame=3, events=events, completed=True, worldGeneration=1)
        intent = dict(game=3, fixture=pin, acknowledged=True, requestAttempted=True)
        state = dict(game=3, fixture=pin, ownedWorldGeneration=1, initialWorldTransition=transition,
                     gameplayBootstrap=dict(loadedFixture=True), initialFixtureLoadIntent=intent)
        reply = 'sex=1|active=TRUE|generation=6|ledger=0|status=0'
        result = dict(rig={'leases': 1}, contacts={'beast': [{'generation': 9}]})

        def check(value=reply, previous=0):
            return verify_fixture(state, pin, 'female', previous, value, result)

        self.assertEqual(check()['ledger'], 0)
        dormant = reply.replace('ledger=0|status=0', 'ledger=108|status=10')
        self.assertEqual(check(dormant, 108)['ledger'], 108)
        for bad in (reply.replace('TRUE', 'False'), dormant, reply.replace('generation=6', 'generation=10')):
            with self.assertRaises(ValueError):
                check(bad)
        for row, field, bad in ((intent, 'game', 4), (intent, 'fixture', dict(pin, saveStem='other')),
                                (transition, 'afterGame', 4), (transition, 'events', events[1:]),
                                (transition, 'worldGeneration', 2), (state['gameplayBootstrap'], 'loadedFixture', False)):
            old, row[field] = row[field], bad
            with self.assertRaises(ValueError):
                check()
            row[field] = old

    def test_active_contacts_during_hit_marks_require_actual_load_and_unchanged_body(self):
        from player_impacts import SAMPLES, build, score
        spec = build()
        self.assertEqual(spec['startMode'], 'new-game')
        self.assertTrue(spec['requireSaveCustody'])
        self.assertFalse({'platform', 'console'} & {s['tool'] for s in spec['steps']})
        self.assertEqual(len({s['name'] for s in spec['steps']}), len(spec['steps']))
        body = [dict(path=f'0.3.{i}', name=f'Body{i}', vertexCount=20, triangleCount=10) for i in range(21)]
        marks = [dict(path=f'0.4.{i}', name='SkinnedDecal', vertexCount=22, triangleCount=12) for i in range(44)]

        def frame(rows):
            return dict(truncated=False, actor=dict(cell=0x0A01A5C6, runtimeHandle=39),
                        geometry=dict(status='inventory', perspective='third-person', origin='engine_world',
                                      matchCount=len(rows), matches=rows))

        def mesh(name):
            return frame(body if name == 'forward-0' else body + marks)

        active = 'sex=1|active=TRUE|ledger=108|generation=6|status=4'
        data = {'contacts forward': active, 'contacts after sparring': active,
                'contacts restored': active.replace('status=4', 'status=10'), 'verified combat health': 300}
        for i in range(SAMPLES):
            for name, value in [('alive', False), ('health', 270), ('combat', True), ('contacts', active)]:
                data[f'effects {i} {name}'] = value
        self.assertEqual(score(mesh, data.__getitem__)['above64'], SAMPLES)
        for wrong in (active.replace('108', '17'), active.replace('generation=6', 'generation=7')):
            with self.assertRaises(ValueError):
                score(mesh, (data | {'effects 11 contacts': wrong}).__getitem__)
        busy = active.replace('status=4', 'status=8|busyRetries=20')
        with self.assertRaisesRegex(ValueError, 'peak load'):
            score(mesh, (data | {'effects 0 contacts': busy}).__getitem__)
        for altered in [body + marks[:-1], body[:-1] + marks, body + [dict(marks[0], name='Gear')] + marks]:
            with self.assertRaises(ValueError):
                score(lambda n: mesh(n) if n == 'forward-0' else frame(altered), data.__getitem__)

    def test_contact_controls_are_opt_in_and_reserved_slots_are_not_live(self):
        from player_run import verify_contacts
        from player_scene import DIRECTIONS, scenario
        for sex, count in [('female', 108), ('male', 95)]:
            steps = scenario(sex, contacts=True)['steps']
            plain = [s for s in steps if s['args'].get('script') != 'CLAWContactReadback']
            self.assertEqual(plain, scenario(sex)['steps'])
            self.assertEqual(len(steps) - len(plain), len(DIRECTIONS) + 1)
            base = f'sex={int(sex == "female")}|active=TRUE|generation=2|ledger={count}|status='
            live, human = [base + '4'] * len(DIRECTIONS), base + '10'
            self.assertTrue(verify_contacts(sex, count, live + [human])['reserved'])
            busy = base + '8|busyRetries=20'
            settled = base + '4|busyRetries=1'
            samples = verify_contacts(sex, count, [busy, settled, busy, human])
            self.assertEqual([row['busyRetries'] for row in samples['beast']], [20, 1, 20])
            with self.assertRaisesRegex(ValueError, 'No observed contact acknowledgment'):
                verify_contacts(sex, count, [busy] * len(live) + [human])
            for invalid in (settled + '|status=4', settled + '00', base + '8|busyRetries=2'):
                with self.assertRaises(ValueError):
                    verify_contacts(sex, count, [invalid, *live[1:], human])
            for bad in (live, live + [base + '4'], live + [base + '6'],
                        [base + '8'] * len(live) + [human], live + [human.replace('TRUE', 'FALSE')],
                        [live[0].replace('generation=2', 'generation=1'), *live[1:], human]):
                with self.assertRaises(ValueError):
                    verify_contacts(sex, count, bad)
            with self.assertRaises(ValueError):
                verify_contacts(sex, count - 1, live + [human])

    def test_timer_must_finish_and_remain_off(self):
        from player_run import verify_timer
        from player_scene import RETURN_SAMPLES
        rows = [True] * 3 + [False] * (RETURN_SAMPLES - 3)
        verify_timer(rows)
        for bad in (rows[:-1], [True] * len(rows), rows[:-2] + [True, False], rows[:-1] + [0]):
            with self.assertRaises(ValueError):
                verify_timer(bad)

    def test_player_scene_observes_the_natural_lifecycle(self):
        from player_scene import INPUTS, PROBES, RETURN_SAMPLES, scenario

        for sex in INPUTS:
            steps = scenario(sex)['steps']
            by_name = {s['name']: s for s in steps}
            self.assertEqual(len(steps), len(by_name))
            calls = [s['args'].get('function') for s in steps]
            self.assertEqual(calls.count('Cast'), 1)
            self.assertTrue({'SetRace', 'VrikSetSetting', 'SetValue'}.isdisjoint(calls))
            self.assertTrue(by_name['Nord restored']['guardWorld'])
            self.assertEqual(sum(n.startswith('return-') for n in by_name), RETURN_SAMPLES)
            for shape, ids in PROBES.items():
                request = by_name['mesh ' + shape]['args']['request']
                self.assertEqual(request['selection']['indices'], ids)
                self.assertTrue(request['selection']['topology'])

    def test_human_race_alone_does_not_prove_human_geometry(self):
        from player_run import restoration
        from player_scene import RETURN_SAMPLES

        def snapshot(i, name):
            row = dict(name=name, vertexCount=10, triangleCount=4)
            return dict(truncated=False, producerFrame=i, geometry=dict(status='inventory',
                        origin='engine_world', perspective='third-person', matches=[row], matchCount=1))

        original = snapshot(1, '3BA')
        delayed = [snapshot(i + 2, 'body' if i < 4 else '3BA') for i in range(RETURN_SAMPLES)]
        self.assertEqual(restoration(original, delayed, 'female')['firstMatch'], 5)
        for index in (7, -1):
            invalid = deepcopy(delayed)
            invalid[index]['geometry']['matches'][0]['name'] = 'wolf'
            with self.assertRaisesRegex(ValueError, 'reappeared'):
                restoration(original, invalid, 'female')
        for invalid in (delayed[:-1], delayed[:1] * RETURN_SAMPLES,
                        [snapshot(i + 1, 'body') for i in range(RETURN_SAMPLES)]):
            with self.assertRaises(ValueError):
                restoration(original, invalid, 'female')
        with self.assertRaises(ValueError):
            restoration(original, delayed, 'male')

    def test_independent_of_name_case_and_order(self):
        report, state, step = sample()
        other = deepcopy(step)
        other['result']['geometry']['matches'].reverse()
        other['result']['producerFrame'] += 1
        other['result']['sample']['sequence'] = other['evidence']['provider']['sample']['sequence'] = 2
        verdict = compare(report, state, [step, other])
        self.assertEqual((verdict['visible'], verdict['shapes'], verdict['frames']), (3, 6, [35, 36]))
        self.assertFalse(verdict['eyeVisibilityEvaluated'])
        self.assertTrue(verdict['sizesComplete'])

    def test_missing_extent_is_partial_and_never_replaced_by_file_values(self):
        report, state, step = sample()
        row = step['result']['geometry']['matches'][0]
        row.update(countSource='unavailable', vertexCount=0, triangleCount=0)
        verdict = compare(report, state, [step])
        self.assertFalse(verdict['sizesComplete'])
        self.assertEqual(verdict['missingSizes'], {'body': [35]})
        row['vertexCount'] = 15
        with self.assertRaisesRegex(ValueError, 'geometry'):
            compare(report, state, [step])

    def test_reject_equal_totals_wrong_head(self):
        report, state, step = sample()
        rows = step['result']['geometry']['matches']
        rows[1]['appCulled'], rows[4]['appCulled'] = True, False
        with self.assertRaisesRegex(ValueError, 'visibility'):
            compare(report, state, [step])

    def test_reject_impostor_or_extra_shapes(self):
        for index, patch in ((3, dict(name='wrong')), (0, dict(path='0.1.2')), (1, dict(skinned=False)),
                             (4, dict(triangleCount=11)), (2, dict(vertexCount=14)), (1, dict(path='0.7.0')),
                             (6, dict(name='Body')), (6, dict(path='0.7.6')), (6, dict(path='0.7.6.2'))):
            report, state, step = sample()
            step['result']['geometry']['matches'][index].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                compare(report, state, [step])

    def test_reject_wrong_profile_or_runtime(self):
        report, state, step = sample()
        files = state['vrSkseDispatch']['prelaunchVfs']['observation']['files']
        for row, changes in (
                (files[0], dict(real='D:/other')), (files[1], dict(sha256='unreviewed')),
                (files[2], dict(status='verified')), (report['playerProfile'], dict(sha256='opposite')),
                (report['cases']['female-0']['firstPerson'], dict(nif='different')),
                (step['result'], dict(truncated=True)), (step['result']['actor'], dict(form=21)),
                (step['result']['geometry'], dict(perspective='first-person')),
                (step['result']['process'], dict(pid=101)), (step['evidence'], dict(runId='foreign')),
                (step['evidence']['provider']['sample'], dict(epoch=9))):
            original = row.copy()
            row.update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                compare(report, state, [step])
            row.update(original)

    def test_no_reused_frame_or_changed_root(self):
        report, state, step = sample()
        with self.assertRaises(ValueError):
            compare(report, state, [step, step])
        other = deepcopy(step)
        other['result']['producerFrame'] += 1
        with self.assertRaisesRegex(ValueError, 'out-of-order'):
            compare(report, state, [step, other])
        other['result']['sample']['sequence'] = other['evidence']['provider']['sample']['sequence'] = 2
        other['result']['actor']['runtimeHandle'] += 1
        with self.assertRaisesRegex(ValueError, 'Actor'):
            compare(report, state, [step, other])

    def test_batched_vfs_requires_each_pin_once(self):
        report, state, step = sample()
        proof = state['vrSkseDispatch']['prelaunchVfs']
        rows = proof.pop('observation')['files']
        groups = [dict(complete=True, files=[r]) for r in rows]
        proof['batches'] = [dict(recheck=g) for g in groups]
        self.assertEqual(compare(report, state, [step])['frames'], [35])
        groups[-1]['files'] = [dict(rows[0], path=rows[0]['path'].upper())]
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            compare(report, state, [step])
        groups[-1]['files'] = []
        with self.assertRaisesRegex(ValueError, 'Unobserved'):
            compare(report, state, [step])
