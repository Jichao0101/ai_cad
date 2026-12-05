"""输入隔离测量契约；不以数值替身证明CATIA复制行为。"""
import unittest
from ai_cad.steering_wheel import design_inputs


class DesignInputTests(unittest.TestCase):
    def test_curve_direction_reversal_preserves_geometry(self):
        original = {'family': 'curve', 'positions_mm': [0,0,0, 0,5,0, 0,10,0], 'size': 10}
        reverse = {**original, 'positions_mm': [0,10,0, 0,5,0, 0,0,0]}
        self.assertEqual(design_inputs._compare(original, reverse), 0)

    def test_location_scale_or_family_change_rejected(self):
        original = {'family': 'surface', 'positions_mm': [1,2,3], 'size': 0.05}
        for changes in ({'positions_mm': [1,2,4]}, {'size': 50000}, {'family': 'curve'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                design_inputs._compare(original, {**original, **changes})

    def test_invalid_bindings_rejected_before_document_access(self):
        for objects in ({}, [], {'': []}):
            with self.assertRaisesRegex(ValueError, 'bindings'):
                design_inputs.create(None, None, objects)


if __name__ == '__main__':
    unittest.main()
