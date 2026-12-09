"""截交预览使用登记基准，临时文档与输入版本由同一调用负责。"""
import copy
import json
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch
from ai_cad import input_catalog


class SectionCatalogTests(unittest.TestCase):
    def setUp(self):
        self.definition = json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        self.definition['input_snapshot'] = {'frozen':'test-only'}
        self.original, self.scratch = Mock(), Mock()
        self.app = Mock()
        self.app.Documents.NewFrom.return_value = self.original
        self.app.Documents.Add.return_value = self.scratch

    def run_preview(self, failure=None):
        with ExitStack() as stack:
            verify = stack.enter_context(patch('ai_cad.input_bindings.verify'))
            imported = stack.enter_context(patch('ai_cad.steering_wheel.design_inputs.create',return_value={'up_to_date':1}))
            symmetry = stack.enter_context(patch('ai_cad.steering_wheel.native_symmetry.create',return_value={'up_to_date':1}))
            intersect = stack.enter_context(patch('ai_cad.steering_wheel.section_sources.intersect',
                return_value=[{'reference':object(),'length_mm':12,'samples_mm':list(range(9))}]))
            if failure:intersect.side_effect=failure
            result = input_catalog.section_curves(self.app,self.definition)
            self.assertEqual(verify.call_count,2)
            params = self.definition['steps'][1]['parameters']
            symmetry.assert_called_once_with(self.scratch,
                [[params['object_paths'][name] for name in pair] for pair in params['point_pairs']],
                params['object_paths'][params['column_binding']],params['positive_normal'])
            imported.assert_called_once()
            return result

    def test_same_registered_symmetry_and_serializable_candidates(self):
        result = self.run_preview()
        self.assertEqual(json.loads(json.dumps(result)),result)
        self.assertNotIn('reference',result['candidates'][0])
        self.assertEqual(len(result['roles']),10)
        self.original.Close.assert_called_once();self.scratch.Close.assert_called_once()
        self.original.Save.assert_not_called();self.scratch.Save.assert_not_called()

    def test_intersection_failure_closes_owned_documents(self):
        with self.assertRaisesRegex(ValueError,'intersection failure'):
            self.run_preview(ValueError('intersection failure'))
        self.original.Close.assert_called_once();self.scratch.Close.assert_called_once()

    def test_unknown_prefix_rejected_before_any_cad_creation(self):
        self.definition['steps'][1]['operation']='unsupported'
        with patch('ai_cad.input_bindings.verify'), self.assertRaisesRegex(ValueError,'prefix'):
            input_catalog.section_curves(self.app,self.definition)
        self.app.Documents.NewFrom.assert_not_called()

    def test_source_version_change_after_read_rejects_preview(self):
        with patch('ai_cad.input_bindings.verify',side_effect=[None,ValueError('version changed')]), \
                patch('ai_cad.steering_wheel.design_inputs.create',return_value={'up_to_date':1}), \
                patch('ai_cad.steering_wheel.native_symmetry.create',return_value={'up_to_date':1}), \
                patch('ai_cad.steering_wheel.section_sources.intersect',return_value=[]):
            with self.assertRaisesRegex(ValueError,'version changed'):
                input_catalog.section_curves(self.app,self.definition)
        self.original.Close.assert_called_once();self.scratch.Close.assert_called_once()
