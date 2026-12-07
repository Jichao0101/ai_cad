import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from ai_cad.steering_wheel import surface_offset


class SurfaceOffsetTests(unittest.TestCase):
    def setUp(self):
        self.feature = Mock()
        self.factory = Mock()
        self.factory.AddNewOffset.return_value = self.feature
        self.part = SimpleNamespace(HybridShapeFactory=self.factory, UpdateObject=Mock())
        self.doc = SimpleNamespace(Part=self.part)
        self.container = Mock()

    def test_explicit_exceptions_registered_before_update_without_auto_suppression(self):
        faces = [object(), object()]
        observed = []
        self.part.UpdateObject.side_effect = lambda _: observed.append(
            (self.feature.SuppressMode, self.feature.AddTrickyFace.call_count))
        surface_offset.create(self.doc, self.container, 'Offset', object(), 3, True,
                              tricky_faces=faces)
        self.assertEqual(observed, [(False, 2)])
        self.assertEqual([c.args[0] for c in self.feature.AddTrickyFace.call_args_list], faces)

    def test_update_failure_is_not_retried_with_auto_suppression(self):
        self.part.UpdateObject.side_effect = RuntimeError('invalid surface')
        with self.assertRaisesRegex(RuntimeError, 'invalid surface'):
            surface_offset.create(self.doc, self.container, 'Offset', object(), 6.2, True)
        self.part.UpdateObject.assert_called_once()
        self.assertFalse(self.feature.SuppressMode)
        self.feature.AddTrickyFace.assert_not_called()

    def test_invalid_input_rejected_before_creation(self):
        for value in (0, -3, float('nan'), True):
            with self.assertRaises(ValueError):
                surface_offset.create(self.doc, self.container, 'Offset', object(), value, True)
        self.factory.AddNewOffset.assert_not_called()


if __name__ == '__main__':
    unittest.main()
