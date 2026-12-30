import runpy
import unittest
from pathlib import Path

tune = runpy.run_path(str(Path(__file__).resolve().parents[1] / "src/motion_trial.py"))["tune"]


class MotionTrial(unittest.TestCase):
    def test_only_horizontal_damping(self):
        xml = (b'<generic-constraint bodyA="A" bodyB="B">'
               b'<linearDamping x="0.65" y="0.65" z="0.8" />'
               b'<linearStiffness x="13" y="15" z="9" /></generic-constraint>')
        self.assertEqual(tune(xml * 2), xml.replace(b'0.65', b'0.75') * 2)

    def test_no_partial_or_repeated_tuning(self):
        with self.assertRaises((ValueError, RuntimeError)):
            tune(b'<generic-constraint bodyA="A"><linearDamping z="0.8"/></generic-constraint>')
