import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from ai_cad.steering_wheel import multi_extract


class MultiExtractTests(unittest.TestCase):
    def setUp(self):
        self.feature = Mock()
        self.factory = Mock()
        self.factory.AddNewExtractMulti.return_value = self.feature
        self.part = SimpleNamespace(HybridShapeFactory=self.factory, UpdateObject=Mock())
        self.doc = SimpleNamespace(Part=self.part)
        self.support = Mock()
        self.settings = dict(propagation=2, complementary=False, federated=False,
                             distance_threshold=0.1, angular_threshold=0.5,
                             curvature_threshold=0.98, distance_active=False,
                             angular_active=False, curvature_active=False)

    def test_seed_is_explicit_constraint_and_propagation_is_not_face_count(self):
        self.feature.GetNbConstraints.return_value = 1
        seed = object()
        multi_extract.create(self.doc, self.support, 'Bottom', [seed], self.settings)
        self.feature.AddConstraintTolerant.assert_called_once_with(
            seed, 2, False, False, 0.1, 0.5, 0.98, 1)
        self.feature.SetDistanceThresholdActivity.assert_called_once_with(1, False)
        self.part.UpdateObject.assert_called_once_with(self.feature)

    def test_missing_constraint_is_failure_even_if_update_returns(self):
        self.feature.GetNbConstraints.return_value = 1
        with self.assertRaisesRegex(ValueError, 'constraint table'):
            multi_extract.create(self.doc, self.support, 'Bridge',
                                 [object(), object()], {**self.settings, 'propagation': 3})

    def test_empty_selection_does_not_modify_document(self):
        with self.assertRaisesRegex(ValueError, 'explicit current-document'):
            multi_extract.create(self.doc, self.support, 'Empty', [], self.settings)
        self.factory.AddNewExtractMulti.assert_not_called()
        self.support.AppendHybridShape.assert_not_called()


if __name__ == '__main__':
    unittest.main()
