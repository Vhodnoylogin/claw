import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from visibility_intervention import check_series, HIDDEN, VISIBLE


def example():
    rows = {}
    for index, (angle, side) in enumerate(
            (angle, side) for angle in ('neutral', 'downward') for side in ('before', 'after')):
        records = [{'name': name, 'appCulled': name in HIDDEN or name == 'fur_back'}
                   for name in sorted(VISIBLE | HIDDEN)]
        mesh = dict(id=42, geometryDetails=records, geometryDetailsComplete=True,
                    geometries=len(records), appCull={'effective': False})
        slot = dict(slot=2, item=0xCDD86, addon=0xCDD87, clone=42)
        sample = dict(actor=20, base=7, race=0xCDD84, sex=1, cameraStateId=9, cell=0x32AE7,
                      runtimeHandle=100, qpcBegin=2*index, qpcEnd=2*index+1, distinctRoots=[mesh],
                      views={'thirdPerson': dict(available=True, active=[slot], buffered=[]),
                             'firstPerson': dict(available=True, active=[], buffered=[])})
        rows[f'{angle}-{side}-series-topology-raw'] = dict(
            status='ready', pid=10, nonce=index, epoch=1, schema='claw-vr-model-topology/8', sample=sample)
    return dict(game={'pid': 10}, measurements=rows)


@unittest.skipUnless(find_spec("cv2"), "OpenCV needed for mirror comparison")
class MirrorTest(unittest.TestCase):
    def test_live_state_retries_only_the_checkpoint_open(self):
        import visibility_optics as opt
        with patch.object(opt.time, 'sleep') as pause, patch.object(opt, 'read') as read:
            read.side_effect = [FileNotFoundError(), PermissionError(), {'id': 'valid'}]
            self.assertEqual(opt.live_state(Path('run')), {'id': 'valid'})
            self.assertEqual(pause.call_count, 2)
            for exc, count in [(PermissionError, 5), (ValueError, 1), (OSError, 1)]:
                read.reset_mock()
                read.side_effect = exc
                with self.assertRaises(exc):
                    opt.live_state(Path('run'))
                self.assertEqual(read.call_count, count)

    def test_deep_comparison_crosses_holds_without_swapping_eyes_or_angles(self):
        import visibility_optics as opt
        samples = [(f'{label}-{index}', angle, side, (label, index, side))
                   for label, angle in [('deep', 60), ('feet', 75)]
                   for index in (10, 17) for side in ('left', 'right')]

        def check(a, b):
            self.assertEqual((a[0], 27 - a[1], a[2]), b)
            return .2, -.4

        with patch.object(opt, 'held_pairs', return_value=samples), patch.object(
                opt, 'points', side_effect=lambda f: f), patch.object(
                opt, 'displacement', side_effect=check) as shift, patch.object(
                opt, 'patch_counts', return_value={'matched': 2, 'scored': 3}) as count:
            rows = opt.compare_deep('a', 'b', None)
            self.assertEqual(len(rows), 8)
            with patch.object(opt, 'held_pairs', side_effect=[samples[1:], samples]):
                with self.assertRaisesRegex(ValueError, 'Missing counterpart'):
                    opt.compare_deep('a', 'b', None)
            shift.side_effect = None
            for delta in [(30., 0.), (0., float('nan'))]:
                shift.return_value = delta
                with self.assertRaisesRegex(ValueError, 'Different background'):
                    opt.compare_deep('a', 'b', None)
            shift.return_value = (0., 0.)
            count.return_value = {'scored': 0}
            with self.assertRaisesRegex(ValueError, 'Uninformative'):
                opt.compare_deep('a', 'b', None)

    def test_record_only_a_live_pair_in_the_original_hold(self):
        import json
        from tempfile import TemporaryDirectory
        from visibility_optics import record_hold
        from test_active_view import sample

        _, state, row = sample()
        scene = dict(steps=[dict(name=n) for n in ("down-1", "down-9", "gaze 0")])
        row["evidence"]["step"] = dict(index=1, name="down-9")
        angles = dict(orientationDegrees=0, translationMetres=0)
        proof = dict(pose=dict(pitchDownDegrees=25), inHoldDrift=[angles] * 3)
        for case in ("good", "world", "late", "other", "tracking"):
            with self.subTest(case=case), TemporaryDirectory() as root:
                directory = Path(root)
                run = directory / "runs/owned"
                run.mkdir(parents=True)
                state.update(done=False, restored=False, scenario=scene, scenarioHash="scenario",
                             configuration=dict(runtime=root), preflight=dict(runtime="OpenVR"))
                (directory / "scenario.json").write_text(json.dumps(scene))
                (run / "state.json").write_text(json.dumps(state))
                (run / "step-001.json").write_text(json.dumps(row))
                record = directory / "eyes-down-9/verified.json"

                def capture(runtime, game, folder):
                    self.assertEqual((runtime, game), ("OpenVR", state["game"]))
                    start = json.loads((run / "state.json").read_bytes())
                    folder.mkdir()
                    if case == "late":
                        (run / "step-002.json").touch()
                    if case == "world":
                        start["ownedWorldGeneration"] += 1
                    if case == "other":
                        start["game"]["pid"] += 1
                    (run / "state.json").write_text(json.dumps(start))

                def read_pair(folder, game):
                    return dict(proof, inHoldDrift=[]) if case == "tracking" else proof

                args = (directory, run, "down-9", capture, read_pair)
                if case == "good":
                    self.assertEqual(record_hold(*args), (1, 1))
                    self.assertEqual(json.loads(record.read_bytes())["frame"], 35)
                    with self.assertRaises(FileExistsError):
                        record_hold(*args)
                else:
                    with self.assertRaises(ValueError):
                        record_hold(*args)
                    self.assertFalse(record.exists())

    def test_room_control_uses_the_same_eye_and_pitch(self):
        import visibility_optics as opt
        control = [(hold, pitch, side, side + hold)
                   for hold, pitch in (("forward-10", 0), ("forward-17", 0), ("down-16", 25))
                   for side in ("left", "right")]
        trial = [("down-9", 25, "right", "x"), ("level-14", 0, "left", "y")]
        with (patch.object(opt, "held_pairs", side_effect=[control, trial, control, trial]),
              patch.object(opt, "points", side_effect=lambda frame: "features " + frame),
              patch.object(opt, "held_comparison") as compare):
            compare.return_value = dict(center={"scored": 7}, lower={"scored": 2})
            self.assertEqual(len(opt.compare_holds("run", "reference", None)), 2)
            self.assertEqual([args.args for args in compare.call_args_list], [
                ("features rightforward-17", "rightdown-16", "x", 25),
                ("features leftforward-17", "leftforward-17", "y", 0)])
            compare.return_value["lower"]["scored"] = 0
            with self.assertRaisesRegex(ValueError, "textured"):
                opt.compare_holds("run", "reference", None)

    def test_turn_requires_the_right_yaw_and_must_end_before_the_next_turn(self):
        from visibility_optics import hold_pitch
        from math import cos, sin, radians
        c, s = cos(radians(55)), sin(radians(55))
        steps = ["gaze up", "gaze left", "left-10", "left-17", "gaze right", "right-10", "gaze deep"]
        pose = dict(rotation=[[c, 0, s], [0, 1, 0], [-s, 0, c]], translationMetres=[0, 1.65, 0],
                    pitchDownDegrees=0)
        proof = dict(pose=pose, inHoldDrift=[dict(orientationDegrees=0, translationMetres=0)] * 3)
        self.assertEqual(hold_pitch("left-10", 2, 3, steps, proof), 0)
        for name, first, last in [("right-10", 5, 5), ("left-10", 2, 4)]:
            with self.assertRaises(ValueError):
                hold_pitch(name, first, last, steps, proof)

    def test_pose_and_step_interval_are_independent_guards(self):
        from visibility_optics import hold_pitch
        steps = ["down-1", "down-9", "down-16", "gaze 0", "level-8", "level-14", "Nord restored"]
        drift = dict(orientationDegrees=.01, translationMetres=.0009)
        sample = dict(pose={"pitchDownDegrees": 25}, inHoldDrift=[drift] * 3)
        self.assertEqual(hold_pitch("down-9", 1, 2, steps, sample), 25)
        for name, first, last in [("down-1", 0, 1), ("down-9", 2, 2), ("down-16", 2, 1),
                                  ("down-16", 2, 3), ("level-8", 4, 5)]:
            with self.subTest(name=name, first=first, last=last), self.assertRaises(ValueError):
                hold_pitch(name, first, last, steps, sample)
        for invalid in [[], [drift] * 2, [drift, drift, dict(drift, orientationDegrees=float("nan"))],
                        [drift, dict(drift, translationMetres=.001), drift]]:
            with self.assertRaises(ValueError):
                hold_pitch("down-9", 1, 2, steps, dict(sample, inHoldDrift=invalid))

    def test_uniform_tiles_are_not_matches(self):
        import numpy as np
        from visibility_optics import central_agreement, patch_counts
        source = np.zeros((200, 300), dtype=np.uint8)
        source[32:128, 32:128] = np.random.default_rng(0).integers(256, size=(96, 96))
        self.assertEqual(patch_counts(source, source, [32, 150], [32]), dict(total=2, scored=1, matched=1))
        self.assertEqual(patch_counts(source, np.zeros_like(source), [32], [32])['matched'], 0)
        with self.assertRaises(ValueError):
            patch_counts(source, source, [0], [32])
        uniform = np.zeros((2880, 2748), dtype=np.uint8)
        with self.assertRaisesRegex(ValueError, 'Uninformative'):
            central_agreement(uniform, uniform)

    def test_tracking_change_can_precede_the_pixels(self):
        import numpy as np
        import visibility_optics as opt
        frame = np.zeros((2880, 2748), dtype=np.uint8)
        with patch.object(opt, 'points', return_value=None), patch.object(opt, 'displacement') as movement:
            for shift in [(0, 0), (0, 639), (30, -639), (0, float('nan'))]:
                movement.return_value = shift
                with self.assertRaises(ValueError):
                    opt.held_comparison(None, frame, frame, 25)
            movement.return_value = (.1, -638.7)
            self.assertEqual(opt.held_comparison(None, frame, frame, 25)['center']['scored'], 0)


class VisibilityTest(unittest.TestCase):
    def test_mask_on_active_clone(self):
        self.assertEqual(check_series(example(), ['fur_back']), sorted(VISIBLE - {'fur_back'}))

    def test_unmodified_or_different_mask(self):
        for names in ([], ['body'], ['head'], ['fur_back', 'FUR_BACK']):
            with self.subTest(names=names), self.assertRaises(ValueError):
                check_series(example(), names)

    def test_discontinuities(self):
        for key, value in [('runtimeHandle', 10), ('qpcBegin', 1), ('actor', 21)]:
            data = example()
            data['measurements']['downward-after-series-topology-raw']['sample'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_series(data, ['fur_back'])

    def test_duplicate_and_incomplete_surface_readbacks(self):
        for duplicate in (True, False):
            data = example()
            mesh = data['measurements']['neutral-before-series-topology-raw']['sample']['distinctRoots'][0]
            if duplicate:
                mesh['geometryDetails'][0] = mesh['geometryDetails'][1]
            else:
                mesh['geometryDetailsComplete'] = False
            with self.assertRaises(ValueError):
                check_series(data, ['fur_back'])

    def test_second_active_or_buffered_attachment_invalidates_comparison(self):
        for view in ('firstPerson', 'thirdPerson'):
            for bank in ('active', 'buffered'):
                data = example()
                sample = data['measurements']['neutral-after-series-topology-raw']['sample']
                sample['views'][view][bank].append(dict(slot=2, item=0xCDD86, addon=0xCDD87, clone=42))
                with self.subTest(view=view, bank=bank), self.assertRaises(ValueError):
                    check_series(data, ['fur_back'])

    def test_refused_read_and_wrong_owner_are_not_negative_evidence(self):
        for problem in ('refused', 'pid', 'mask'):
            data = example()
            row = data['measurements']['downward-after-series-topology-raw']
            if problem == 'refused':
                row.pop('sample')
                row['status'] = 'refused'
            elif problem == 'pid':
                row['pid'] = 11
            else:
                row['sample']['distinctRoots'][0]['geometryDetails'][0]['appCulled'] = 0
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                check_series(data, ['fur_back'])
