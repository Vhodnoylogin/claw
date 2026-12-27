"""Small negative controls for the offline-to-engine comparisons."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import numpy as np

import creature_motion as motion
import creature_readback as live
import fsmp_frames as fsmp


def transform(x=0., scale=1.):
    return dict(rotation=np.eye(3).tolist(), translation=[x, 0., 0.], scale=scale)


class JointFrames(unittest.TestCase):
    def test_center_is_subtracted_before_scaling(self):
        node = np.eye(4)
        node[0, 3] = 9
        native = transform(10)
        self.assertEqual(fsmp.frame_error(native, node, np.array([1, 0, 0]), 1.25), (0, 0))
        self.assertEqual(fsmp.frame_error(native, node, np.zeros(3), 1.25), (1.25, 0))
        for bad in (-1., 1.1, np.nan):
            node[0, 0] = bad
            with self.assertRaises(ValueError):
                fsmp.frame_error(native, node, np.zeros(3), 1.)

    def test_reject_unknown_offset(self):
        center = ('<centerOfMassTransform><basis x="0" y="0" z="0" w="1"/>'
                  '<origin x="1" y="0" z="0"/></centerOfMassTransform>')
        def parse(t):
            return fsmp.centers(ET.fromstring(f'<system><bone name="A">{t}</bone></system>'))
        self.assertEqual(parse(center)["A"].tolist(), [1, 0, 0])
        for bad in (center * 2, center.replace('w="1"', 'w="0"'), center.replace('x="1"', 'x="nan"')):
            with self.assertRaises(ValueError):
                parse(bad)

    def test_require_increasing_steps_from_one_owner(self):
        bodies = [dict(actor=20, node=n, bodyIndex=i, perspective="third-person",
                       runtimeHandle=50) for i, n in enumerate("AB")]
        joint = {"a": dict(bodies[0]), "b": dict(bodies[1]), "enabled": True,
                 "frameOffsetA": transform(), "frameOffsetB": transform(),
                 "frameSource": "hdtSMP64.PostStep.btGeneric6DofSpring2Constraint"}
        def packet(i):
            return (None, None, {"fsmp": dict(ready=True, truncated=False, droppedCallbacks=0,
                    status="observed" if i else "armed", step=i, unresolvedBodies=0,
                    bodyCount=2 if i else 0, bodies=bodies if i else [], constraints=[joint] if i else [])})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            xml = root / "physics.xml"
            xml.write_text('<system><bone name="A"/><bone name="B"/></system>')
            manifests = root / "test-extensions"
            manifests.mkdir()
            (manifests / "solver.json").write_text('{"id":"autotest.fsmp","version":"1.0.1"}')
            managed = root / "managed.json"
            managed.write_text(json.dumps(dict(run=tmp)))
            points = {n.lower(): dict(matrix=np.eye(4).tolist(), body=n) for n in "AB"}
            ref = dict(physics=dict(sha256=fsmp.digest(xml), setup=dict(joints=[dict(frames=points)])))
            def evaluate(ids):
                with patch("gravity_evidence.extension_samples", return_value=map(packet, ids)):
                    return fsmp.compare_frames(managed, ref, xml, 1., 50)
            self.assertEqual([i["ends"] for i in evaluate([0, 1, 4, 8])], [2] * 3)
            for bad in ([0, 1, 2], [0, 2, 2, 4], [2, 1, 3], [0, 1, 0, 3]):
                with self.assertRaises(ValueError):
                    evaluate(bad)
            joint["a"]["runtimeHandle"] = 51
            with self.assertRaisesRegex(ValueError, "owner"):
                evaluate([1, 2, 3])


class CreaturePhysics(unittest.TestCase):
    def test_use_complete_tri_vector_and_restore_editor(self):
        from unittest.mock import Mock

        bench = Mock()
        bench.morphs.return_value = ["A", "B"]
        bench.morph_deltas.side_effect = lambda name, channel: {} if channel == "A" else None
        shape = bench.model.shape.return_value
        shape.vertex_count = 2
        shape.verts = np.array([[0., 0., 0.], [1., 2., 3.]])
        bench.sliders.return_value = {"B": .75}
        bench.deformed.return_value = shape.verts + [0, 1, 0]
        ref = dict(name="body", vertices=2, indices=[1], rest=[[1., 2., 3.]])
        self.assertEqual(live.with_morphs(bench, ref, {"A": .125})["rest"], [[1, 3, 3]])
        self.assertEqual(ref["rest"], [[1, 2, 3]])
        bench.set_sliders.assert_called_with({"B": .75}, replace=True)
        for bad in ({}, {"A": 1., "B": 0.}, {"A": float("inf")}):
            with self.assertRaises(ValueError):
                live.with_morphs(bench, ref, bad)
        bench.deformed.side_effect = RuntimeError()
        with self.assertRaises(RuntimeError):
            live.with_morphs(bench, ref, {"A": .125})
        bench.set_sliders.assert_called_with({"B": .75}, replace=True)
        rows = list(motion.morph_reads("0x0D000901", ["A"], "before", effective=True))
        self.assertEqual(rows[0]["args"]["skee"]["refs"], ["0x0D000901"])
        self.assertEqual(rows[1]["args"]["args"], [{"form": "0x0D000901"}, "A", "CLAW.Distribution"])
        with self.assertRaises(ValueError):
            list(motion.morph_reads("0x0D000901", ["A", "A"], "after"))

    def test_inventory_preserves_runtime_case_and_qualified_path(self):
        models = {k: dict(name="body" if k == "werewolf" else "WolfREDUCED", vertices=10,
                           triangles=12, indices=[0, 7]) for k in motion.SPECIES}
        seen = {k: [dict(name=m["name"].upper(), skinned=True, dynamic=False, path="0.3.0",
                         vertexCount=10, triangleCount=12)] for k, m in models.items()}
        for edition in ("se", "vr"):
            prep = motion.steps(edition, 13, models)
            self.assertFalse(any(x["name"].startswith("Push") for x in prep))
            self.assertEqual([s["args"]["request"]["selection"] for s in prep
                              if s["tool"] == "test-extension"], [dict(includeHavok=True)] * 2)
            plan = motion.steps(edition, 13, models, seen)
            self.assertEqual(len(plan), len({s["name"] for s in plan}))
            reads = [x["args"]["request"] for x in plan if x["tool"] == "test-extension"]
            self.assertEqual(len(reads), 34)
            self.assertEqual(reads[-1]["targetFormId"], 0x0D000901)
            self.assertEqual(reads[-1]["selection"]["name"], "BODY")
            self.assertEqual(reads[-1]["selection"]["path"], "0.3.0")
            turns = [x for x in plan if x["tool"] == "console"]
            self.assertEqual(len(turns), int(edition == "se"))
        for bad in ([], seen["wolf"] * 2, [dict(seen["wolf"][0], dynamic=True)]):
            with self.assertRaises(ValueError):
                motion.inventory_match(bad, models["wolf"])

    def test_havok_and_animated_pose_have_distinct_origins(self):
        ref = dict(bone="pelvis", p1=[1, 0, 0], p2=[3, 0, 0], radius=2, offset=np.eye(4))
        shape = dict(kind="capsule", status="available", space="body_local",
                     radiusGameUnits=4, a=[2, 0, 0], b=[6, 0, 0])
        b = dict(node="pelvis", shape=shape, bodyWorld=None, membership="detached")
        self.assertEqual(live.capsule(b, ref, 2), dict(localGU=0, radiusGU=0))
        b.update(bodyWorld=transform(10), nodeWorld=transform(8, 2), membership="cell_world")
        with self.assertRaises(ValueError):
            live.capsule(b, ref, 2)
        shape.update(space="world", localA=shape["a"], localB=shape["b"], a=[12, 0, 0], b=[16, 0, 0])
        self.assertEqual(live.capsule(b, ref, 2), dict(radiusGU=0, localGU=0, nodeGU=2,
                                                      originGU=2, rigidGU=0))

    def test_capsule_and_degenerate_sphere(self):
        ends = np.array([[[0., 0, 0], [4., 0, 0]], [[9., 0, 0]] * 2])
        points = [[2., 0, 0], [2., 1., 0], [6., 0, 0], [9., 0, 0]]
        np.testing.assert_allclose(live.envelope_gaps(points, ends, [1., 1.5]), [-1., 0., 1., -1.5])

    def test_cross_frame_and_stale_palette(self):
        win = dict(frameBefore=11, frameAfter=11, consistent=True, traversalComplete=True,
                   clock="steady_clock", frameStable=True, knockState=6, knockStateBefore=6,
                   knockStateAfter=6, knockStateStable=True, startNs=3, endNs=10)
        g = dict(window=win, sameFrameHavok=True, lighting=dict(armedId=9, armedFrame=11))
        row = dict(producerFrame=11, actor={"form": 9}, lifecycleEpoch=3,
                   poseWindow=dict(win, startNs=4), geometry=g)
        self.assertEqual(live.check_window(row), 11)
        with self.assertRaises(ValueError):
            live.check_window(dict(row, poseWindow=dict(win, frameAfter=12)))
        later = deepcopy(row)
        prior = dict(id=9, status="pass_observed", frameBefore=11, frameAfter=11,
                     armedFrame=11, sameFrameAsArm=True, pipelineActivity=True, sameFrameHavok=True,
                     ia=dict(indexMatch=True, vertexMatch=True), paletteMatchesCache=True,
                     palette=dict(status="available", cacheFrame=11))
        later["geometry"]["lighting"]["previous"] = prior
        self.assertTrue(live.measured_pass(row, later))
        self.assertFalse(live.measured_pass(row, dict(later, lifecycleEpoch=4)))
        self.assertFalse(live.measured_pass(row, dict(later, actor={"form": 10})))
        for change in (dict(palette=None), dict(palette=dict(status="available", cacheFrame=10)),
                       dict(id=8), dict(ia=None), dict(sameFrameHavok=False)):
            later["geometry"]["lighting"]["previous"] = dict(prior, **change)
            self.assertFalse(live.measured_pass(row, later))


if __name__ == "__main__":
    unittest.main()
