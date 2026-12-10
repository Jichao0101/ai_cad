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

    def test_incomplete_or_invalid_late_setting_never_creates_a_feature(self):
        missing = dict(self.settings)
        del missing['curvature_active']
        for settings in (None, missing, {**self.settings, 'curvature_active': 1},
                         {**self.settings, 'curvature_threshold': float('nan')},
                         {**self.settings, 'propagation': True}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                multi_extract.create(self.doc, self.support, 'Invalid', [object()], settings)
        self.factory.AddNewExtractMulti.assert_not_called()
        self.support.AppendHybridShape.assert_not_called()

    def test_missing_last_reference_is_rejected_before_any_creation(self):
        with self.assertRaisesRegex(ValueError, 'explicit current-document'):
            multi_extract.create(self.doc, self.support, 'Invalid', [object(), None], self.settings)
        self.factory.AddNewExtractMulti.assert_not_called()

    def test_guide_preflight_uses_the_same_settings_contract(self):
        import json
        from pathlib import Path
        from ai_cad.steering_wheel import rim_guides, flow
        definition = json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        step = next(s for s in definition['steps'] if s['operation']=='rim_guides')
        values = {k:v['default'] for k,v in definition['parameters'].items()}
        parameters = flow.resolve(step['parameters'], values)
        rim_guides.validate(parameters)
        last = list(parameters['guides'].values())[-1]['constraint']
        last['curvature_threshold'] = -1
        with self.assertRaisesRegex(ValueError, 'Invalid extraction tolerance'):
            rim_guides.validate(parameters)


if __name__ == '__main__':
    unittest.main()
