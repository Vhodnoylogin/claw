import math
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "main/python/physics"))
import breast_gravity as trial


class BreastGravityTest(unittest.TestCase):
    def setUp(self):
        self.rig, _ = trial.fsmp._load_rig()
        full = self.rig.core_chains(trial.fsmp.common.source.NODES, trial.P1_BONES)
        self.chains = full[2:]
        tail_bones = {"Tails", *full[2][1]}
        root = ET.fromstring(trial.fsmp.render_xml(breast=True))
        for child in list(root):
            if child.get("name", child.get("bodyB")) not in tail_bones:
                root.remove(child)
        self.tail_xml = ET.tostring(root)
        self.offsets = dict.fromkeys(trial.P1_BONES, (0, 1.3292, 1.4944))

    def test_only_breast_gravity_changes_between_trials_and_tail_parameters_are_retained(self):
        control = ET.fromstring(trial.render_trial(self.tail_xml, 0.0, self.offsets))
        candidate = ET.fromstring(trial.render_trial(self.tail_xml, trial.GRAVITY_FACTOR, self.offsets))
        tail = ET.fromstring(self.tail_xml)
        self.assertEqual([self.rig.signature(c) for c in tail],
                         [self.rig.signature(c) for c in list(candidate)[:len(tail)]])
        for bone in trial.P1_BONES:
            candidate_bone = candidate.find(f"bone[@name='{bone}']")
            self.assertEqual(candidate_bone.findtext("gravity-factor"), "0.25")
            self.assertEqual(candidate_bone.find("centerOfMassTransform/origin").get("y"), "1.3292")
            joint = candidate.find(f"generic-constraint[@bodyB='{bone}']")
            self.assertEqual(joint.get("bodyA"), bone.replace("Breast P1", "PreBreast P1"))
            self.assertGreater(float(joint.find("angularUpperLimit").get("x")),
                               float(joint.find("angularUpperLimit").get("y")))
            candidate_bone.find("gravity-factor").text = "0"
        self.assertEqual(self.rig.signature(candidate), self.rig.signature(control))

    def test_legacy_validator_still_refuses_mass_frames_and_trial_requires_explicit_values(self):
        payload = trial.render_trial(self.tail_xml, .10, self.offsets)
        with self.assertRaisesRegex(ValueError, "Unknown or duplicate motion parameter"):
            self.rig.validate_core(payload, self.chains)
        control = ET.fromstring(payload)
        control.find(f"bone[@name='{trial.P1_BONES[0]}']/{self.rig.COM}").clear()
        # Restore the transform name and test an empty transform, not a missing setting.
        with self.assertRaisesRegex(ValueError, "Unknown frame layout"):
            self.rig.validate_core(ET.tostring(control), self.chains, center_of_mass=trial.P1_BONES)

    def test_bilateral_tilted_frames_convert_model_forward_to_a_downward_gravity_torque(self):
        angle = math.pi / 3
        rotation = np.array([[1, 0, 0], [0, math.cos(angle), math.sin(angle)],
                             [0, -math.sin(angle), math.cos(angle)]])
        nodes = {}
        for x, bone in zip((-1, 1), trial.P1_BONES, strict=True):
            parent = np.eye(4)
            parent[:3, :3] = rotation
            parent[:3, 3] = (x, 0, 0)
            transform = parent.copy()
            transform[:3, 3] += rotation[:, 1]
            nodes[bone] = SimpleNamespace(global_transform=transform,
                                          parent=SimpleNamespace(name=bone.replace("Breast P1", "PreBreast P1"),
                                                                 global_transform=parent))
        with patch.object(trial, "matrix", side_effect=lambda measured: measured):
            frames = trial.inspect_mass_frames(SimpleNamespace(nodes=nodes), "test")
        for frame in frames.values():
            np.testing.assert_allclose(rotation @ frame["localCenterOfMass"], (0, 2, 0), atol=1e-12)
            torque = np.cross(frame["modelPreBreastToMass"], (0, 0, -1))
            self.assertLess(torque[0], 0)
            np.testing.assert_allclose(torque[1:], (0, 0), atol=1e-12)

    def test_trial_rejects_gravity_outside_engine_range(self):
        for factor in (math.nan, -0.001, 1.001, math.inf):
            with self.subTest(factor=factor), self.assertRaisesRegex(ValueError, "gravity factor"):
                trial.render_trial(self.tail_xml, factor, self.offsets)
