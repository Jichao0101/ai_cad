"""截面工序依赖与业务边界；实际创建证据另存真实CAD报告。"""
import json
import unittest
from pathlib import Path
from ai_cad.steering_wheel import flow, section_offset


class SectionOffsetTests(unittest.TestCase):
    def test_local_change_preserves_upstream_basis_and_guides(self):
        path = Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_rim_guides_flow.json'
        definition = json.loads(path.read_text(encoding='utf-8'))
        steps = flow.ordered_steps(definition)
        self.assertEqual(steps[-1]['inputs']['source'], steps[-2]['output'])
        plan = flow.rebuild_plan(definition, {'section9_offset_mm'}, [s['id'] for s in steps])
        self.assertEqual(plan['execute'], ['section9_offset', 'section9_profile', 'section_sources', 'section12_offsets', 'section12_profile', 'section6_offsets', 'section6_profile', 'rim_segments', 'rim_end_sections', 'rim_bridges', 'rim_finish'])
        self.assertEqual(plan['retained'], [s['id'] for s in steps[:5]])
        params = flow.resolve(next(s for s in steps if s['id']=='section9_offset')['parameters'], {'section9_offset_mm': -6.2})
        section_offset.validate(params)
        self.assertEqual(definition['parameters']['section9_offset_mm']['business_range_status'], 'not_provided')
        for invalid in (0, True, float('nan'), float('inf')):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                section_offset.validate({**params, 'offset_mm': invalid})
