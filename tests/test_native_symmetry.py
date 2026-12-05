"""关联基准的几何接纳条件；不以单元测试替代真实CAD读回。"""
import unittest
from unittest.mock import patch

from ai_cad.steering_wheel import native_symmetry


class NativeSymmetryTests(unittest.TestCase):
    def test_column_outside_plane_or_tilted_is_rejected(self):
        plane = {'point_mm': [0, 5, 0], 'normal': [0, 1, 0], 'midpoints_mm': [[0, 5, 0], [20, 5, 0]]}
        for start, direction in [([0, 6, 0], [0, 0, 1]), ([0, 5, 0], [0, 1, 1])]:
            with self.subTest(start=start, direction=direction):
                with patch.object(native_symmetry, '_array', side_effect=[start * 3, direction]):
                    with self.assertRaisesRegex(ValueError, 'Column axis must lie'):
                        native_symmetry._check_column(object(), plane)

    def test_column_in_translated_plane_is_accepted_in_either_direction(self):
        plane = {'point_mm': [0, 5, 0], 'normal': [0, 1, 0], 'midpoints_mm': [[0, 5, 0], [20, 5, 0]]}
        for direction in ([0, 0, 1], [0, 0, -1]):
            with patch.object(native_symmetry, '_array', side_effect=[[12, 5, -10] * 3, direction]):
                native_symmetry._check_column(object(), plane)

    def test_coincident_lines_are_rejected_but_distinct_parallel_lines_define_plane(self):
        plane = {'point_mm': [0, 5, 0], 'normal': [0, 1, 0], 'midpoints_mm': [[0, 5, 0], [20, 5, 0]]}
        with patch.object(native_symmetry, '_array', side_effect=[[10, 5, 0] * 3, [1, 0, 0]]):
            with self.assertRaisesRegex(ValueError, 'Coincident'):
                native_symmetry._check_column(object(), plane)
        with patch.object(native_symmetry, '_array', side_effect=[[10, 5, 3] * 3, [1, 0, 0]]):
            native_symmetry._check_column(object(), plane)


if __name__ == '__main__':
    unittest.main()
