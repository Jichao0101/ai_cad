"""最终截面距离覆盖与报告边界；替身测量不构成CATIA实测证据。"""
import unittest
from unittest.mock import Mock

from ai_cad.steering_wheel.section_pair_profiles import measure_wrap_clearance
from ai_cad.steering_wheel.checks import engineering_report
from ai_cad.engineering_report import render_html
from clients.plugin_panel import report_text


class FinalProfileTests(unittest.TestCase):
    def measure(self, values):
        document, sketch = Mock(), Mock()
        sketch.GeometricElements.Item.return_value.Construction = False
        document.GetWorkbench.return_value.GetMeasurable.return_value.GetMinimumDistance.side_effect = values
        spec = {'lines': [{'name': 'L1', 'construction': False}, {'name': 'helper', 'construction': True},
                          {'name': 'L2', 'construction': False}]}
        result = measure_wrap_clearance(document, sketch, spec)
        self.assertEqual(document.GetWorkbench.return_value.GetMeasurable.call_count, 10)
        self.assertNotIn('Profile12_helper', [c.args[0] for c in sketch.GeometricElements.Item.call_args_list])
        return result

    def test_all_edges_and_sources_contribute_including_zero_distance(self):
        measured = self.measure([9, 8, 7, 6, 5, 4, 3, 2, 1, 0])
        self.assertEqual(measured['minimum_distance_mm'], 0)
        self.assertEqual([r['minimum_distance_mm'] for r in measured['curves']], [8, 6, 4, 2, 0])
        self.assertEqual(measured['status'], 'measured')
        self.assertEqual(measured['criterion_status'], 'not_defined_for_final_profile_distance')

    def test_missing_or_invalid_pair_never_becomes_complete_minimum(self):
        for value in [float('nan'), -1, RuntimeError('unavailable')]:
            with self.subTest(value=value):
                measured = self.measure([6, value] + [7]*8)
                self.assertEqual(measured['status'], 'not_executed')
                self.assertIsNone(measured['minimum_distance_mm'])
                self.assertIsNone(measured['curves'][0]['minimum_distance_mm'])
                self.assertEqual(measured['curves'][1]['minimum_distance_mm'], 7)

    def test_report_keeps_unjudged_evidence_and_drops_invalidated_output(self):
        measured = self.measure([6.2]*10)
        state = {'run_id': 'fixture', 'revision': 1,
                 'flow': {'engineering_checks': ['Q04'], 'steps': [
                     {'id': 'profile', 'operation': 'section_pair_profiles', 'output': 'profile'}]},
                 'outputs': {'profile': {'file': 'profile.CATPart', 'sha256': 'hash',
                                        'measurements': {'q04_profile_measurement': measured}}}}
        report = engineering_report(state)
        self.assertEqual(report['ds_status'], 'not_evaluated')
        self.assertEqual(report['passed'], 0)
        self.assertEqual(report['results'][0]['status'], 'not_implemented')
        self.assertIn('已测量，未判定', render_html(report, 'report.json'))
        self.assertIn('6.2 mm', report_text([report]))
        state['outputs'] = {}
        self.assertEqual(engineering_report(state)['results'][0]['final_profile_evidence'], [])


if __name__ == '__main__':
    unittest.main()
