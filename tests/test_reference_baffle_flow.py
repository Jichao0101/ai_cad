import json
import math
import unittest
from pathlib import Path

from ai_cad.steering_wheel import checks, flow, runtime


class ReferenceBaffleFlowTest(unittest.TestCase):
    def setUp(self):
        self.definition = json.loads((Path(__file__).resolve().parents[1] /
            'src/ai_cad/steering_wheel/workflows/reference_baffle_flow.json').read_text(encoding='utf-8'))

    def test_second_angle_preserves_profile_and_rebuilds_downstream(self):
        plan = flow.rebuild_plan(self.definition, {'draft_second_angle_deg'}, ['profile', 'solid'])
        self.assertEqual(plan['retained'], ['profile'])
        self.assertEqual(plan['execute'], ['solid', 'assembly'])

    def test_successful_update_cannot_hide_parameter_substitution(self):
        step = self.definition['steps'][1]
        results = checks.evaluate(step, {'up_to_date': 1, 'draft_parameter_mismatches': 1})
        self.assertTrue(results[0]['passed'])
        self.assertFalse(results[1]['passed'])
        self.assertTrue(self.definition['steps'][-1]['requires_confirmation'])

    def test_missing_business_bounds_still_reject_invalid_numbers(self):
        specs = self.definition['parameters']
        self.assertEqual(runtime.values_for(specs, {'draft_second_angle_deg': 9}),
                         {'draft_second_angle_deg': 9.0})
        for value in [math.nan, math.inf, True, '9']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                runtime.values_for(specs, {'draft_second_angle_deg': value})
        with self.assertRaises(ValueError):
            runtime.values_for({'x': {'default': 10, 'min': 8, 'max': 12}}, {'x': 13})


if __name__ == '__main__':
    unittest.main()
