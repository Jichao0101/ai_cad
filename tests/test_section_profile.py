"""真实样件配置的驱动/参考语义及局部重跑契约。"""
import json
import unittest
from pathlib import Path
from ai_cad.steering_wheel import flow, section_profile


class SectionProfileTests(unittest.TestCase):
    def test_width_rerun_keeps_six_upstream_steps(self):
        path = Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_rim_guides_flow.json'
        definition = json.loads(path.read_text(encoding='utf-8'))
        steps = flow.ordered_steps(definition)
        plan = flow.rebuild_plan(definition, {'section9_width_mm'}, [s['id'] for s in steps])
        self.assertEqual(plan['execute'], ['section9_profile', 'section_sources', 'section12_offsets', 'section12_profile', 'section6_offsets', 'section6_profile', 'rim_segments', 'rim_end_sections', 'rim_bridges', 'rim_finish'])
        self.assertEqual(plan['retained'], [s['id'] for s in steps[:6]])
        self.assertEqual(steps[-1]['inputs']['source'], steps[-2]['output'])
        self.assertEqual(definition['parameters']['section9_width_mm']['business_range_status'], 'not_provided')

    def test_source_measured_distance_is_not_driving(self):
        spec = json.loads(Path(section_profile.__file__).with_name('section9_profile.json').read_text(encoding='utf-8'))
        constraints = {c['name']: c for c in spec['constraints']}
        self.assertEqual(constraints['偏移.168']['mode'], 1)
        self.assertEqual(constraints['偏移.178']['dimension'], 13)
        self.assertEqual(len([line for line in spec['lines'] if not line['construction']]), 10)
        for width in (True, 0, -1, float('nan')):
            with self.subTest(width=width), self.assertRaises(ValueError):
                section_profile.validate({'surface_path': [], 'width_mm': width})
