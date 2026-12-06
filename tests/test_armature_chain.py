import json
import unittest
from pathlib import Path
from ai_cad.steering_wheel import flow


class ArmatureChainTests(unittest.TestCase):
    """历史定义保护依赖语义；当前可执行入口另按注册表验证。"""
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.definition = json.loads((root / 'archive/steering_workflows/reference_armature_flow.json').read_text(encoding='utf-8'))
        self.steps = flow.ordered_steps(self.definition)

    def test_spokes_consume_this_run_baffle_with_both_confirmation_gates(self):
        self.assertEqual(set(self.definition['external_objects']), {'step2'})
        locators = next(s for s in self.steps if s['id'] == 'spoke_locators')
        baffle = next(s for s in self.steps if s['id'] == 'baffle_assembly')
        self.assertEqual(locators['inputs']['source'], baffle['output'])
        self.assertEqual([s['id'] for s in self.steps if s.get('requires_confirmation')],
                         ['baffle_assembly', 'spoke_assembly'])

    def test_tension_keeps_baffle_while_draft_invalidates_downstream(self):
        completed = [s['id'] for s in self.steps]
        tension = flow.rebuild_plan(self.definition, {'first_spline_start_tension'}, completed)
        self.assertEqual(tension['execute'], ['spoke_bridges', 'spoke_assembly'])
        draft = flow.rebuild_plan(self.definition, {'draft_second_angle_deg'}, completed)
        self.assertEqual(draft['retained'], ['baffle_profile'])
        self.assertIn('spoke_locators', draft['invalidated'])
        self.assertIn('spoke_assembly', draft['invalidated'])

    def test_generated_rim_baffle_chain_uses_upstream_geometry(self):
        root = Path(__file__).resolve().parents[1]
        definition = json.loads((root / 'src/ai_cad/steering_wheel/workflows/reference_rim_baffle_flow.json').read_text(encoding='utf-8'))
        steps = flow.ordered_steps(definition)
        self.assertEqual(len(steps), 19)
        self.assertEqual(set(definition['external_objects']), {'design_source'})
        profile = steps[16]
        self.assertEqual(profile['inputs']['source'], steps[15]['output'])
        self.assertNotIn('plane_reference', profile['parameters'])
        self.assertNotIn('frame', profile['parameters'])
        self.assertEqual(profile['parameters']['upstream_bindings']['axis_path'][0]['name'], 'B10_AssociativeAxis')
        plan = flow.rebuild_plan(definition, {'draft_second_angle_deg'}, [s['id'] for s in steps])
        self.assertEqual(plan['execute'], ['baffle_solid', 'baffle_assembly'])
        self.assertEqual(len(plan['retained']), 17)
        self.assertEqual([s['id'] for s in steps if s.get('requires_confirmation')], ['origin', 'baffle_assembly'])

    def test_stage_file_workflows_are_not_service_entries(self):
        root = Path(__file__).resolve().parents[1]
        registry = json.loads((root/'clients/workflows.json').read_text())['workflows']
        self.assertFalse(set(registry) & {'reference_baffle','reference_spoke','reference_armature'})
        for filename in registry.values():
            definition=json.loads((root/'clients'/filename).resolve().read_text(encoding='utf-8'))
            flow.ordered_steps(definition)
            for step in definition['steps']:
                if step['operation'].startswith('reference_baffle_'):
                    self.assertIn('upstream_bindings',step['parameters'])
                    self.assertNotIn('plane_reference',step['parameters'])
                    self.assertNotIn('frame',step['parameters'])


if __name__ == '__main__':
    unittest.main()
