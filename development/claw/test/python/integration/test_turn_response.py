import unittest
from turn_response import local, scenario, sample, NODES, PAIRS, TUNING_016


class TurnReadback(unittest.TestCase):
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
