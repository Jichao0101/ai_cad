import unittest

from ai_cad.steering_wheel import section_pair_profiles as profiles


class SectionPairProfileTests(unittest.TestCase):
    def test_self_intersection_rejected_even_with_nonzero_shoelace_area(self):
        with self.assertRaisesRegex(ValueError, 'Self-intersecting'):
            profiles._polygon_area([[0,0],[3,3],[0,3],[2,0]])

    def test_concave_profile_is_allowed(self):
        self.assertEqual(profiles._polygon_area([[0,0],[4,0],[4,4],[2,2],[0,4]]), 12)

    def test_source_contours_and_reference_dimension(self):
        for clock in ('12','6'):
            spec = profiles._specification(clock)
            vertices = [spec['points'][name] for name in spec['cycle_points']]
            self.assertAlmostEqual(profiles._polygon_area(vertices), 87.48132344383612, places=7)
        spec = profiles._specification('12')
        self.assertEqual(spec['reference_measurement']['mode'], 1)
        self.assertNotIn('偏移.156', [c['name'] for c in spec['constraints']])
