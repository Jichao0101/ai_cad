"""连续半圈 9 点跨度试验，覆盖真实流程依赖和副本失败边界。"""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

from ai_cad.steering_wheel import flow, rim_guides, runtime, sections

ROOT = Path(__file__).resolve().parents[1]


class SpanTrialTests(unittest.TestCase):
    def setUp(self):
        definition = json.loads((ROOT/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text('utf8'))
        definition['design_policy'] = dict(new_input=True)
        guide = definition['steps'][4]
        for group in guide['parameters']['guides'].values():
            group['edges'] = [dict(length_mm=600)]
        cases = json.loads((ROOT/'migration/g3-continuous-guide.json').read_text('utf8'))['cases']
        self.stations = cases[0]['stations']
        self.other = cases[1]['stations']['nine']
        self.failure = dict(step='rim_segments', operation='reference_rim', phase='failed',
                            failed_phase='in_flight', effect_scope='isolated_stage_v1',
                            failure_kind='nine_sweep_update', documents=[dict(id='doc',phase='closed')],
                            document_failure=dict(id='doc',phase='closed'))
        self.state = dict(flow=definition, attempts=[{}], parameters={}, events=[], executions=[self.failure],
                          completed=[s['id'] for s in definition['steps'][:12]],
                          outputs={guide['output']:dict(measurements=dict(reopened_verified=True,stations=self.stations))},
                          status='waiting_parameter')
        self.pending = self.state['pending_parameter'] = runtime._span_trial(self.state)
        self.assertIsNotNone(self.pending)

    def test_measured_pair_and_downstream_plan(self):
        nine = self.stations['nine']
        length = nine['source_length_mm']
        lo,hi = self.other['cut_ratios']
        span = (hi-lo)*length/2
        ratios = rim_guides.cut_ratios('nine',nine['station_ratio']*length,length,
                                       dict(shared=True,overrides={},nine_half_span_mm=span))
        for actual,expected in zip(ratios,(lo,hi)):
            self.assertAlmostEqual(actual,expected)
        with patch.object(runtime,'verify_versions'):
            values,plan = runtime.plan_resume(self.state,dict(nine_half_span_mm=span))
            for value in (True,0,-1,float('nan'),float('inf'),self.pending['previous_mm'],
                          self.pending['exclusive_limit_mm']):
                with self.assertRaises(ValueError):
                    runtime.plan_resume(self.state,dict(nine_half_span_mm=value))
        self.assertEqual(values,{})
        self.assertEqual(plan['retained'],self.state['completed'][:4])
        self.assertEqual(plan['invalidated'],self.state['completed'][4:])
        self.assertIn('rim_segments',plan['execute'])
        self.assertEqual(plan['execute'][0],'rim_guides')

    def test_ambiguous_effects_and_conflicting_trials(self):
        for change in (dict(saves=[{}]),dict(documents=[]),dict(effect_scope=None),
                       dict(document_failure=dict(id='doc',phase='release_unknown')),
                       dict(failure_kind=None),dict(cleanup=[dict(status='unknown')])):
            state=deepcopy(self.state)
            state['executions'][0].update(change)
            self.assertIsNone(runtime._span_trial(state))
        self.state['embedded_trials']={'nine_cut_1':.4}
        self.assertIsNone(runtime._span_trial(self.state))
        self.state['embedded_trials']={}
        self.state['attempts']*=self.state['flow']['max_attempts']
        self.assertIsNone(runtime._span_trial(self.state))

    def test_only_stale_feature_with_update_failure(self):
        for code,updated,expected in ((-2147467259,False,sections.RibUpdateError),
                                      (-2147467259,True,OSError),(-1,False,OSError)):
            doc=Mock()
            error=OSError()
            error.hresult=-2147352567
            error.excepinfo=(0,None,None,None,0,code)
            doc.Part.Update.side_effect=error
            doc.Part.IsUpToDate.return_value=updated
            with self.assertRaises(expected):
                sections.sweep(doc,Mock(),Mock(),Mock(),'Rim9')

    def test_attempt_history_with_technical_retry(self):
        state=dict(attempts=[{}, {}, {}],embedded_trials=dict(nine_half_span_mm=70),
                   events=[dict(event='parameter_retry',attempt=2,parameter='nine_half_span_mm',value=70)])
        candidate=flow.effective_candidate(state,{})
        self.assertEqual(candidate,dict(nine_half_span_mm=70))
        self.assertEqual(flow.effective_attempts(state),[{},candidate,candidate])
