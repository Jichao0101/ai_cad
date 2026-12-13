"""最终截面距离覆盖与报告边界；替身测量不构成CATIA实测证据。"""
import unittest
from unittest.mock import Mock

from ai_cad.steering_wheel.section_pair_profiles import measure_wrap_clearance
from ai_cad.steering_wheel.checks import engineering_report
from ai_cad.engineering_report import render_html
from clients.plugin_panel import report_text


class FinalProfileTests(unittest.TestCase):
    def measure(self, values, clock='12'):
        document, sketch = Mock(), Mock()
        sketch.GeometricElements.Item.return_value.Construction = False
        document.GetWorkbench.return_value.GetMeasurable.return_value.GetMinimumDistance.side_effect = values
        spec = {'lines': [{'name': 'L1', 'construction': False}, {'name': 'helper', 'construction': True},
                          {'name': 'L2', 'construction': False}]}
        result = measure_wrap_clearance(document, sketch, spec, clock)
        self.assertEqual(document.GetWorkbench.return_value.GetMeasurable.call_count, 10)
        self.assertEqual([c.args[0] for c in sketch.GeometricElements.Item.call_args_list],
                         [f'Profile{clock}_L1', f'Profile{clock}_L2'] * 5)
        self.assertEqual([r['source'] for r in result['curves']],
                         [f'Section{clock}Source{i}' for i in range(1, 6)])
        return result

    def test_all_edges_and_sources_contribute_including_zero_distance(self):
        measured = self.measure([9, 8, 7, 6, 5, 4, 3, 2, 1, 0])
        self.assertEqual(measured['minimum_distance_mm'], 0)
        self.assertEqual([r['minimum_distance_mm'] for r in measured['curves']], [8, 6, 4, 2, 0])
        self.assertEqual(measured['status'], 'measured')
        self.assertEqual(measured['criterion_status'], 'not_defined_for_final_profile_distance')

    def test_missing_or_invalid_pair_never_becomes_complete_minimum(self):
        for value in [float('nan'), -1, False, '0', RuntimeError('unavailable')]:
            with self.subTest(value=value):
                measured = self.measure([6, value] + [7]*8)
                self.assertEqual(measured['status'], 'not_executed')
                self.assertIsNone(measured['minimum_distance_mm'])
                self.assertIsNone(measured['curves'][0]['minimum_distance_mm'])
                self.assertEqual(measured['curves'][1]['minimum_distance_mm'], 7)

    def test_six_oclock_observations_remain_separate_and_follow_rollback(self):
        curves = [{'source': f'Section6Source{i}', 'readback_offset_mm': (-1)**i * i,
                   'offset_mm': 99} for i in range(5, 0, -1)]
        state = {'run_id': 'fixture', 'revision': 1,
                 'flow': {'engineering_checks': ['Q04', 'Q05'], 'steps': [
                     {'id': 'offset', 'operation': 'section_pair_offsets', 'output': 'offset',
                      'parameters': {'clock': '6'}},
                     {'id': 'profile', 'operation': 'section_pair_profiles', 'output': 'profile'}]},
                 'outputs': {'offset': {'file': 'offset.CATPart', 'sha256': 'a', 'measurements': {'curves': curves}},
                             'profile': {'file': 'profile.CATPart', 'sha256': 'b',
                                         'measurements': {'q05_profile_measurement': self.measure([3.5]*10, '6')}}}}
        report = engineering_report(state)
        twelve, six = report['results']
        self.assertEqual(twelve['final_profile_evidence'], [])
        self.assertEqual(six['status'], 'not_implemented')
        self.assertEqual(six['offset_evidence'][0]['signed_offsets_mm'], [-1, 2, -3, 4, -5])
        self.assertEqual(report['rule_counts']['passed'], 0)
        for output in (report_text([report]), render_html(report, 'report.json')):
            self.assertIn('最终6点轮廓', output)
            self.assertIn('-1、+2、-3、+4、-5', output)
            self.assertIn('3.5', output)
        del state['outputs']['profile']
        for invalid in (None, True, float('nan'), 0):
            curves[0]['readback_offset_mm'] = invalid
            six = engineering_report(state)['results'][1]
            self.assertEqual(six['final_profile_evidence'], [])
            self.assertIsNone(six['offset_evidence'][0]['signed_offsets_mm'])
        curves[0] = curves[1]
        self.assertEqual(engineering_report(state)['results'][1]['offset_evidence'][0]['status'], 'not_executed')
        state['outputs'].clear()
        self.assertEqual(engineering_report(state)['results'][1]['offset_evidence'], [])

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
        self.assertEqual(report['results'][0]['status'], 'not_executed')
        for text in (render_html(report, 'report.json'), report_text([report])):
            self.assertIn('最近轮廓边为 Profile12_L1、Profile12_L2', text)
        missing = self.measure([RuntimeError('not measured')] + [6.2]*9)
        state['outputs']['profile']['measurements']['q04_profile_measurement'] = missing
        incomplete = engineering_report(state)
        for text in (render_html(incomplete, 'report.json'), report_text([incomplete])):
            self.assertIn('Section12Source1 未测全，缺少 Profile12_L1', text)
            self.assertIn('Section12Source2 的无向最小距离为 6.2 mm', text)
        self.assertIn('已测量，未判定', render_html(report, 'report.json'))
        self.assertIn('6.2 mm', report_text([report]))
        state['outputs'] = {}
        self.assertEqual(engineering_report(state)['results'][0]['final_profile_evidence'], [])


if __name__ == '__main__':
    unittest.main()

class ProfileSideTests(unittest.TestCase):
    def test_direction_uses_actual_frame_and_all_vertices(self):
        from ai_cad.steering_wheel.section_pair_profiles import local_profile_side
        frame = [8,5,7, 0,0,-1, 1,0,0]
        vertices = [(2,1),(4,1),(2,3)]
        def side(z):
            return local_profile_side(1,[8,5,z],[8,5,z-1],frame,vertices)['side']
        self.assertEqual(side(7),'toward')
        self.assertEqual(side(2),'away')
        self.assertEqual(side(4),'ambiguous')
        self.assertEqual(side(5),'ambiguous')
        for point in ([8,6,7],[8,5,3],[8,5,float('nan')]):
            with self.assertRaises(ValueError):
                local_profile_side(1,[8,5,7],point,frame,vertices)

    def test_report_keeps_conflicting_sides_out_of_ds_status(self):
        from ai_cad.engineering_report import _clearance_lines
        observation = dict(status='not_executed',curves=[
            dict(source='Section6Source2',side='away'),dict(source='Section6Source3')])
        group = dict(id='Q05',final_profile_evidence=[dict(measurement=dict(local_sides=observation))])
        text = ''.join(_clearance_lines(group))
        self.assertIn('背离轮廓',text)
        self.assertIn('未测全',text)
        self.assertIn('Section6Source3',text)
