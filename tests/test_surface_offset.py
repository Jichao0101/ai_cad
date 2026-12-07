import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ai_cad.steering_wheel import surface_offset


class SurfaceOffsetTests(unittest.TestCase):
    def setUp(self):
        self.feature = Mock()
        self.factory = Mock()
        self.factory.AddNewOffset.return_value = self.feature
        self.part = SimpleNamespace(HybridShapeFactory=self.factory, UpdateObject=Mock())
        self.doc = SimpleNamespace(Part=self.part)
        self.container = Mock()
        setter = patch.object(surface_offset.native_bridge, 'set_surface_offset')
        self.set_native = setter.start()
        self.addCleanup(setter.stop)

    def test_explicit_exceptions_registered_before_update_without_auto_suppression(self):
        faces = [object(), object()]
        observed = []
        self.part.UpdateObject.side_effect = lambda _: observed.append(
            (self.feature.SuppressMode, self.feature.AddTrickyFace.call_count, self.set_native.call_count))
        surface_offset.create(self.doc, self.container, 'Offset', object(), 3, True,
                              native_run_dir='new-report', tricky_faces=faces)
        self.assertEqual(observed, [(False, 2, 1)])
        self.set_native.assert_called_once_with(self.doc, 'new-report', target='Offset', field='constant')
        self.assertEqual([c.args[0] for c in self.feature.AddTrickyFace.call_args_list], faces)

    def test_update_failure_is_not_retried_with_auto_suppression(self):
        self.part.UpdateObject.side_effect = RuntimeError('invalid surface')
        with self.assertRaisesRegex(RuntimeError, 'invalid surface'):
            surface_offset.create(self.doc, self.container, 'Offset', object(), 6.2, True, native_run_dir='new-report')
        self.part.UpdateObject.assert_called_once()
        self.assertFalse(self.feature.SuppressMode)
        self.feature.AddTrickyFace.assert_not_called()

    def test_invalid_input_rejected_before_creation(self):
        for value in (0, -3, float('nan'), True):
            with self.assertRaises(ValueError):
                surface_offset.create(self.doc, self.container, 'Offset', object(), value, True, native_run_dir='new-report')
        self.factory.AddNewOffset.assert_not_called()

    def test_native_failure_does_not_update_or_fall_back(self):
        self.set_native.side_effect = RuntimeError('native result unknown')
        with self.assertRaisesRegex(RuntimeError, 'native result unknown'):
            surface_offset.create(self.doc, self.container, 'Offset', object(), 3, True, native_run_dir='new-report')
        self.set_native.assert_called_once()
        self.part.UpdateObject.assert_not_called()
        self.assertFalse(self.feature.SuppressMode)


if __name__ == '__main__':
    unittest.main()
