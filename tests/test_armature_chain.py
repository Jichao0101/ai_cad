import json
import unittest
from pathlib import Path
from ai_cad.steering_wheel import flow


class ArmatureChainTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[1]
        self.definition = json.loads((root / 'src/ai_cad/steering_wheel/workflows/reference_armature_flow.json').read_text(encoding='utf-8'))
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


if __name__ == '__main__':
    unittest.main()
