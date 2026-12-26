from unittest import TestCase

from ai_cad.operators.geometry.continuity import compare


class PlaneSeam(TestCase):
    def test_distinguishes_normals_and_missing_measurement(self):
        a = dict(start_mm=(0,0,0), middle_mm=(0,1,0), end_mm=(0,2,0))
        b = dict(a, start_mm=a["end_mm"], end_mm=a["start_mm"])
        xy = [0,0,0,1,0,0,0,1,0]
        yz = [0,0,0,0,1,0,0,0,1]
        r = compare(a, b, xy, yz)
        self.assertEqual(r["sample_gap_mm"], 0.)
        self.assertEqual(r["tangent_angle_deg"], 90.)
        b["middle_mm"] = (0,1,1)
        r = compare(a, b, xy, None)
        self.assertEqual(r["sample_gap_mm"], 1.)
        self.assertIsNone(r["plane_curvature_difference_per_mm"])
