from unittest import TestCase

from ai_cad.operators.geometry.projected_gap import check, select_unique


class ProjectionTests(TestCase):
    def test_vertex_identity(self):
        pts = [[1, 0, 0], [1, 0, 0], [5, 2, 0]]
        self.assertEqual(select_unique(pts, [3, 3, 4], 3), 0)
        self.assertIsNone(select_unique(pts, [3, 3, 3], 3))
        self.assertIsNone(select_unique(pts, [3, 3, 4], 0))
        self.assertIsNone(select_unique(pts, [3, 3, 4], 2))
        self.assertIsNone(select_unique(pts, [float("nan"), 3, 4], 3))

    def test_oriented_gap(self):
        for sign in (1, -1):
            a, b = [2, 4+sign*7, 0], [2, 4+sign*10, 0]
            row = check([0, 4, 0], [0, 1, 0], sign*10, a, b, 3, 3, 0, 0)
            self.assertTrue(row["passed"])
            self.assertEqual(row["radius_mm"], 7)

    def test_wrong_side_and_non_normal_line(self):
        for a, b in (([0, -7, 0], [0, -10, 0]), ([0, 7, 0], [.001, 10, 0])):
            self.assertFalse(check([0]*3, [0, 1, 0], 10, a, b, 3, 3, 0, 0)["passed"])

    def test_independent_measurement(self):
        for args in ((1, 3, 0, 0), (3, 1, 0, 0), (3, 3, .01, 0), (3, 3, 0, .01)):
            self.assertFalse(check([0]*3, [0, 1, 0], 10, [0, 7, 0], [0, 10, 0], *args)["passed"])

    def test_reopened_surface_precision(self):
        from unittest.mock import Mock, patch
        from ai_cad.backends.catia.projected_gap import inspect

        workspace = Mock()
        workspace.lookup.return_value = None, {"readback": {}}
        before = dict(area_mm2=187539.14035753394, center_mm=[87.15869545290884, -.41155068282823937, 2.5680906772184975])
        initial = dict(original=before, surface=before, passed=True, surface_point_mm=[0, 7, 0],
                       plane_point_mm=[0, 10, 0], minimum_distance_mm=3.)
        for z, expected in ((2.568090677218486, True), (2.56819, False)):
            after = dict(before, center_mm=[*before["center_mm"][:2], z])
            with patch("ai_cad.backends.catia.projected_gap.measure", return_value=dict(initial, surface=after)):
                result = inspect(None, {"args": {"parent": "id"}}, initial,
                                 workspace=workspace, positive=None, role=None)
            self.assertEqual(result["passed"], expected)
