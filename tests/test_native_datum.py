"""关联原点契约：显式方向及多交点处理，不把替身测试计为CAD验收。"""
import copy
import unittest
from unittest.mock import MagicMock, patch

from ai_cad.steering_wheel import native_datum


class NativeDatumTests(unittest.TestCase):
    def setUp(self):
        self.parameters = {role + '_path': [{'collection': 'HybridShapes', 'name': role}]
                           for role in ('symmetry', 'column', 'seed', 'bottom')}
        self.parameters.update(line_limits_mm=[-50, 50], allow_non_coplanar=False,
                               positive_y=[0, 1, 0], positive_z=[0, 0, 1])

    def test_missing_or_extra_construction_policy_is_rejected(self):
        missing = copy.deepcopy(self.parameters)
        del missing['allow_non_coplanar']
        for parameters in (missing, {**self.parameters, 'extrapolate': True}):
            with self.assertRaises(ValueError):
                native_datum.validate(parameters)
        for value in (0, 1, 'false', None):
            with self.assertRaisesRegex(ValueError, 'explicit boolean'):
                native_datum.validate({**self.parameters, 'allow_non_coplanar': value})

    def test_line_limits_and_axis_orientation_are_validated(self):
        for limits in ([0, 0], [5, 2], [False, 10], [0, float('nan')]):
            with self.assertRaisesRegex(ValueError, 'Line limits'):
                native_datum.validate({**self.parameters, 'line_limits_mm': limits})
        with self.assertRaisesRegex(ValueError, 'orthogonal'):
            native_datum.validate({**self.parameters, 'positive_z': [0, 1, 1]})
        y, z = native_datum.validate({**self.parameters, 'positive_y': [0, -4, 0]})
        self.assertEqual(y, [0, -1, 0])
        self.assertEqual(z, [0, 0, 1])

    def test_multiple_distinct_intersections_are_not_silently_reduced(self):
        doc = MagicMock()
        doc.Selection.Count2 = 2
        with patch.object(native_datum, '_values', side_effect=[[0, 0, 0], [0, 0, 3]]):
            with self.assertRaisesRegex(ValueError, 'one unique point; found 2'):
                native_datum._unique_point(doc, object())
        self.assertEqual(doc.Selection.Clear.call_count, 2)

    def test_duplicate_topological_vertices_are_one_geometric_point(self):
        doc = MagicMock()
        doc.Selection.Count2 = 2
        with patch.object(native_datum, '_values', side_effect=[[1, 2, 3], [1, 2, 3]]):
            self.assertEqual(native_datum._unique_point(doc, object()), [1, 2, 3])
        doc.Selection.Count2 = 0
        with self.assertRaisesRegex(ValueError, 'found 0'):
            native_datum._unique_point(doc, object())

    def test_reference_distance_requires_explicit_side_and_positive_offset(self):
        parameters = {'plane_path': [], 'surface_path': [], 'offset_mm': 30,
                      'reverse_offset': False, 'extremum_type': 0}
        native_datum.validate_reference_distance(parameters)
        for changes in ({'offset_mm': -1}, {'offset_mm': float('inf')}, {'extremum_type': True},
                        {'extremum_type': 2}, {'reverse_offset': 1}, {'precision_mm': 0.01}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                native_datum.validate_reference_distance({**parameters, **changes})

    def test_multiple_extrema_select_only_unique_global_minimum(self):
        first, second = object(), object()
        plane = MagicMock()
        plane.GetMinimumDistance.side_effect = [112.3411, 112.3414]
        with patch.object(native_datum, '_point_candidates', return_value=[([0,0,0], first), ([0,1,0], second)]):
            self.assertIs(native_datum._minimum_candidate(None, None, plane, 112.3411), first)

    def test_tied_minima_and_wrong_extremum_side_are_rejected(self):
        for distances in ([112.3411, 112.3411], [487.658, 487.659]):
            plane = MagicMock()
            plane.GetMinimumDistance.side_effect = distances
            with patch.object(native_datum, '_point_candidates', return_value=[([0,0,0], object()), ([0,1,0], object())]):
                with self.assertRaisesRegex(ValueError, 'unique global minimum'):
                    native_datum._minimum_candidate(None, None, plane, 112.3411)


if __name__ == '__main__':
    unittest.main()
