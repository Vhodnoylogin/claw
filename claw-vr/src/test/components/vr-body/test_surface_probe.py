import unittest

from surface_probe import complete_faces, sightline

FACE = [[-2, -1, 0], [2, -1, 0], [0, 2, 0]]


class SurfaceProbeTests(unittest.TestCase):
    def test_exit_before_near_and_beyond(self):
        for depth, zone in ((3.2, 'before-near'), (4, 'beyond-near'), (6.72, 'beyond-near')):
            result = sightline([FACE], [0, 0, -depth], [0, 0, 2], 4)
            hit, = result['hits']
            self.assertEqual((hit['side'], hit['zone']), ('back', zone))
            self.assertAlmostEqual(hit['signedPlaneDistanceGu'], -depth)
            self.assertAlmostEqual(hit['depthGu'], depth)
            self.assertFalse(result['insideClosedBodyVerified'])
            self.assertFalse(result['renderedPixelsVerified'])

    def test_reversed_winding_and_negative_depth(self):
        hits = sightline([FACE, FACE[::-1]], [0, 0, 3], [0, 0, 1], 4)['hits']
        self.assertEqual([h['side'] for h in hits], ['back', 'front'])
        self.assertTrue(all(h['zone'] == 'behind' and h['depthGu'] == -3 for h in hits))

    def test_unobserved_corner_even_if_packed_weight_is_tiny(self):
        faces = [[0, 1, 2], [1, 2, 3], [1, 2, 4]]
        weights = [[1, 0], [1, 0], [1, 0], [.9999, .0001], [0, 0]]
        self.assertEqual(complete_faces(faces, weights, [True, False]).tolist(), [True, False, False])
        self.assertEqual(complete_faces(faces, weights, [True, True]).tolist(), [True, True, False])
        with self.assertRaises(ValueError):
            complete_faces([[-1, 1, 2]], weights, [True, False])

    def test_missing_hit_cannot_assert_visibility(self):
        result = sightline([FACE, [FACE[0]] * 3], [0, 0, 3], [1, 0, 0], 4)
        self.assertEqual(result['hits'], [])
        self.assertFalse(result['renderedPixelsVerified'])
        self.assertEqual(sightline([FACE], [5, 0, 3], [0, 0, -1], 4)['hits'], [])

    def test_invalid_inputs(self):
        for d, near in [([0, 0, 0], 4), ([0, 1, 0], -1), ([0, float('nan'), 0], 4)]:
            with self.assertRaises(ValueError):
                sightline([FACE], [0, 0, 3], d, near)
