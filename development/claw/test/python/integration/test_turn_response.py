import unittest
from turn_response import local, scenario, sample, spine_rotation, NODES, PAIRS, TUNING_016


class TurnReadback(unittest.TestCase):
    def test_stationary_reversed_and_double_turns_are_not_accepted(self):
        base = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        q = .5 ** .5
        turn = [[q, q, 0], [-q, q, 0], [0, 0, 1]]
        self.assertEqual(spine_rotation(base, turn, 45), 45)
        for first, last in ((base, base), (turn, base), (base, [[0, 1, 0], [-1, 0, 0], [0, 0, 1]])):
            with self.assertRaisesRegex(ValueError, "Spine"):
                spine_rotation(first, last, 45)

    def test_rotated_moving_parent(self):
        parent = dict(rotation=[[0,-1,0],[1,0,0],[0,0,1]], translation=[10,20,30])
        self.assertEqual(local(parent, dict(translation=[8,21,33])), [1,2,3])

    def test_snapshot_guard(self):
        pose = dict(rotation=[[1,0,0],[0,1,0],[0,0,1]], translation=[0,0,0])
        bodies = [dict(node=n, bodyIndex=i, actor=20, perspective="third-person",
                       runtimeHandle=8, post=pose) for i,n in enumerate(NODES)]
        links = [dict(a=dict(bodyIndex=a), b=dict(bodyIndex=b), enabled=True,
                      damping=[.75,.75,.8]) for a,b in [*PAIRS.values(),(1,2),(2,3)]]
        fsmp = dict(status="observed", ready=True, truncated=False, droppedCallbacks=0,
                    diagnostic=False, post=dict(renderFrame=9, observedNs=1),
                    bodies=bodies, constraints=links)
        result = dict(actor=dict(form=20, runtimeHandle=8), fsmp=fsmp, producerFrame=9)
        self.assertEqual(sample(result, .75)[0], 1)
        with self.assertRaises(ValueError):
            sample(result, .65)
        for key,value in [("truncated", True), ("droppedCallbacks", 1), ("status","armed")]:
            with self.assertRaises(ValueError):
                sample(dict(result, fsmp=dict(fsmp, **{key:value})), .75)
        bodies[1]["runtimeHandle"] = 42
        with self.assertRaises(ValueError):
            sample(result, .75)
        bodies[1]["runtimeHandle"] = 8
        for link in links:
            d, x, y = TUNING_016[link["a"]["bodyIndex"], link["b"]["bodyIndex"]]
            link.update(damping=[d, d, .8], stiffness=[x, y, 0])
        self.assertEqual(sample(result, "0.16.0")[0], 1)
        links[0]["stiffness"][0] = 13
        with self.assertRaisesRegex(ValueError, "horizontal stiffness"):
            sample(result, "0.16.0")
        links[0]["stiffness"][0] = 15
        links[-1]["damping"][0] = .8
        with self.assertRaisesRegex(ValueError, "tuning"):
            sample(result, "0.16.0")

    def test_turns(self):
        steps = scenario()["steps"]
        self.assertEqual([steps[i]["args"]["args"][2] for i in (33,44,55,66)], [135,90,45,90])
        self.assertEqual(len(steps), 83)

    def test_scaled_himbo_spring(self):
        pose = dict(rotation=[[1, 0, 0], [0, 1, 0], [0, 0, 1]], translation=[0, 0, 0])
        scale = 1.13
        bodies = [dict(node=n, bodyIndex=i, actor=20, perspective="third-person",
                       runtimeHandle=8, post=pose) for i, n in enumerate((NODES[0], NODES[2]))]
        bodies[1]["mass"] = .16 * scale**3
        link = dict(a=dict(bodyIndex=0), b=dict(bodyIndex=1), upper=[.65 * scale],
                    enabled=True, damping=[.9, .9, .8], stiffness=[k * scale**3 for k in (20, 24, 2)])
        fsmp = dict(status="observed", ready=True, truncated=False, droppedCallbacks=0,
                    diagnostic=False, post=dict(renderFrame=10, observedNs=2), bodies=bodies, constraints=[link])
        frame = dict(actor=dict(form=20, runtimeHandle=8), fsmp=fsmp, producerFrame=10)
        self.assertEqual(sample(frame, "0.16.0", male=True), (2, {"belly": [0, 0, 0]}))
        for field, value in (("stiffness", [20, 24, 2]), ("damping", [.9, .9, .75]), ("upper", [.65])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                sample(dict(frame, fsmp=dict(fsmp, constraints=[dict(link, **{field: value})])),
                       "0.16.0", male=True)
