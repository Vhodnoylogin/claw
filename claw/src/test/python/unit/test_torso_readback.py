import json
from pathlib import Path
from runpy import run_path
import unittest

read = run_path(str(Path(__file__).resolve().parents[1] / "integration/torso_readback.py"))["distinct_surfaces"]


class SplitAudit(unittest.TestCase):
    def test_distinct_even_if_shader_uses_same_colour(self):
        data = [{"name": name, "geometryId": str(i + 1), "coat": "Timber"}
                for i, name in enumerate(("HEAD", "body_CLAWChest", "BODY", "Fur"))]
        raw = json.dumps({"surfaces": data})
        self.assertEqual(read([raw[:42], raw[42:]]), {"head": "1", "body_clawchest": "2", "body": "3"})
        for scene in (data[1:], data + [dict(data[0], name="head")],
                      [dict(data[0], geometryId="2")] + data[1:],
                      [dict(data[0], geometryId="0")] + data[1:]):
            with self.assertRaises(ValueError):
                read([json.dumps({"surfaces": scene})])
