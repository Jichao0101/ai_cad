"""正式新件在执行 CAD 之前按来源隔离，样件只用于演示。"""
import copy
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai_cad.steering_wheel import design_parameters as dp, runtime, flow


class DesignSources(unittest.TestCase):
    def setUp(self):
        self.definition = json.loads(Path(dp.__file__).with_name('workflows').joinpath(
            'reference_generated_armature_flow.json').read_text('utf8'))
        self.steps = self.definition['steps']
        self.definition['design_policy'] = {'new_input':True}

    def test_source_stop_precedes_cad_and_is_reported(self):
        for i in (6,10,11,16,17,18,19,20):
            step = dict(self.steps[i],inputs={},engineering_rules=[])
            step.pop('checks',None)
            definition = dict(self.definition,steps=[step],external_objects={},input_roles={},engineering_checks=['Q02'])
            with self.subTest(step=step['id']),tempfile.TemporaryDirectory() as tmp,patch.object(
                    runtime.cad_execution,'execute') as cad:
                _,s = runtime.start(definition,{},tmp)
                self.assertEqual(s['status'],'needs_input',s.get('error'))
                self.assertEqual(s['engineering_report']['design_scope']['source_issues'],s['input_issues'])
                self.assertEqual(s['input_issues'][0]['category'],'design_source')
                cad.assert_not_called()
                self.assertFalse(s.get('executions'))
            self.assertIsNone(dp.source_issue(dict(definition,design_policy={'new_input':False}),step))

    def test_unapproved_numeric_defaults_wait_even_with_geometry(self):
        values=runtime.validated_values(self.definition,{})
        state=dict(flow=self.definition,parameters=values,outputs={},
                   parameter_sources=dp.initial_sources(self.definition,{},values))
        for i,key in [(2,'reference_offset_mm'),(4,'guide_extension_mm'),(5,'section9_offset_mm')]:
            with patch.object(dp,'_use_margin',return_value=True),patch.object(dp,'_search_edges',return_value=True):
                self.assertEqual(dp.missing_trial(state,self.steps[i])['parameter'],key)
        state['parameter_sources']['reference_offset_mm']='explicit_trial'
        self.assertIsNone(dp.missing_trial(state,self.steps[2]))
