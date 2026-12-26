from unittest import TestCase

from ai_cad.domain.steering_wheel.rim_sections import check_plane, section


class RimSections(TestCase):
    frame = dict(origin_mm=[5, 10, 2], x=[0, 1, 0], y=[-1, 0, 0], z=[0, 0, 1])

    def test_rotated_frame_and_reversed_normal(self):
        for sign in (-1, 1):
            self.assertEqual(check_plane(self.frame, "ZX", [5, 2, 3, 0, sign, 0, 0, 0, 1]), 0)
        self.assertEqual(check_plane(self.frame, "ZY", [4, 10, 7, 1, 0, 0, 0, 0, 1]), 0)

    def test_wrong_axis_and_displacement(self):
        for p in ([5, 2, 3, 1, 0, 0, 0, 0, 1], [6, 2, 3, 0, 1, 0, 0, 0, 1]):
            with self.assertRaises(ValueError):
                check_plane(self.frame, "ZX", p)

    def test_outer_is_distinct_from_station(self):
        result = section(self.frame, "nine", [25, 10, 6], [24, 10, 6], 0, 0)
        self.assertEqual(result["uv_mm"], [-20, 4])
        self.assertEqual(result["station_delta_mm"], 1)
        for k, y in (("twelve", 0), ("six", 20)):
            self.assertEqual(section(self.frame, k, [5, y, 8], [5, y, 6], 0, 0)["uv_mm"], [y-10, 6])

    def test_reject_sign_plane_support_and_inner_point(self):
        for p, gap in (([5, 15, 5], 0), ([6, 0, 5], 0), ([5, 0, 5], .01), ([5, 5, 5], 0)):
            with self.assertRaises(ValueError):
                section(self.frame, "twelve", p, [5, 0, 5], gap, 0)
