"""Check guard conditions and keep the two virtual headset inputs paired."""
from copy import deepcopy
import unittest

import bust_016 as bust


class ViewControls(unittest.TestCase):
    def test_paired_scenarios(self):
        low, high = [bust.scenario(size) for size in (0., 1.)]
        for spec, size in ((low, 0), (high, 1)):
            steps = {step["name"]: step for step in spec["steps"]}
            self.assertEqual(len(steps), len(spec["steps"]))
            self.assertEqual(steps["input"]["args"]["args"], bust.SOURCE + [size])
            self.assertIn({"path": "returned", "equals": size}, steps["human source"]["assert"])
            for pitch in bust.POSES:
                header = f"pitch {pitch}"
                self.assertEqual(steps[header + " heading"]["args"]["self"], bust.PLAYER)
                pose = steps[header + " pose"]["args"]["frame"]
                self.assertEqual([pose[side]["matrix"][-1] for side in ("left", "right")], [-.58, -.58])
        skip = ("input", "human source")
        self.assertEqual(*([r for r in spec["steps"] if r["name"] not in skip] for spec in (low, high)))
        with self.assertRaises(ValueError):
            bust.scenario(.5)

    def test_geometry_source(self):
        name = "body_CLAWChest"
        count, topology = bust.TOPOLOGY[name]
        blob = dict(matches=[dict(name=name, vertexCount=count, appCulled=False)],
                    topology=dict(directFNV64=topology, mappedFNV64=topology), perspective="third-person",
                    stream=dict(source="skinPartition.buffData.rawVertexData", indexSpace="runtime_global"),
                    window=dict(consistent=True, traversalComplete=True), status="available", vertexStatus="available",
                    vertices=[dict(index=i, cpuPosition=[1., 2., 3.]) for i in bust.POINTS[name]])
        self.assertEqual(len(bust.stream(blob, name)), 4)
        for key, bad in (("topology", dict(blob["topology"], directFNV64="bad")),
                         ("vertices", blob["vertices"][::-1]), ("vertices", blob["vertices"][:-1]),
                         ("perspective", "first-person"), ("window", dict(consistent=False))):
            with self.subTest(key=key), self.assertRaises(ValueError):
                bust.stream({**blob, key: bad}, name)

    def test_matches_every_coordinate_not_just_the_extreme(self):
        records = [(k, [(bust.TARGET, .25, [(i, 0, i % 2, 24) for i in ids])])
                   for k, ids in bust.POINTS.items()]
        small = {k: [[1., 2., 3.] for _ in ids] for k, ids in bust.POINTS.items()}
        big = {k: [[1., 2. + .25 * (i % 2), 9.] for i in ids] for k, ids in bust.POINTS.items()}
        self.assertEqual(bust.compare_points(small, big, records, "id")["samples"], 12)
        for z in (9.02, float("nan")):
            wrong = deepcopy(big)
            wrong["ChestBlend"][-1][-1] = z
            with self.subTest(z=z), self.assertRaises(ValueError):
                bust.compare_points(small, wrong, records, "id")
