import unittest
import json
from pathlib import Path

from ai_cad.steering_wheel import section_pair_profiles as profiles
from ai_cad.steering_wheel import flow, section_pair_offsets


class SectionPairProfileTests(unittest.TestCase):
    def test_section_width_reruns_profile_and_solid_consumers(self):
        definition = json.loads((Path(profiles.__file__).parent/'workflows/reference_rim_guides_flow.json').read_text(encoding='utf-8'))
        steps = flow.ordered_steps(definition)
        plan = flow.rebuild_plan(definition, {'section6_width_mm'}, [s['id'] for s in steps])
        self.assertEqual(plan['execute'], ['section6_profile', 'rim_segments', 'rim_end_sections', 'rim_bridges', 'rim_finish'])
        self.assertEqual(len(plan['retained']), 11)
        self.assertEqual(next(s for s in steps if s['id']=='section6_profile')['inputs']['source'], 'section6_offsets_part')
        for invalid in ([6.2]*4, [0]*5, [True]*5, [float('nan')]*5):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                section_pair_offsets.validate({'clock':'6','axis_path':[{}],'offsets_mm':invalid})

    def test_self_intersection_rejected_even_with_nonzero_shoelace_area(self):
        with self.assertRaisesRegex(ValueError, 'Self-intersecting'):
            profiles._polygon_area([[0,0],[3,3],[0,3],[2,0]])

    def test_concave_profile_is_allowed(self):
        self.assertEqual(profiles._polygon_area([[0,0],[4,0],[4,4],[2,2],[0,4]]), 12)

    def test_source_contours_and_reference_dimension(self):
        for clock in ('12','6'):
            spec = profiles._specification(clock)
            vertices = [spec['points'][name] for name in spec['cycle_points']]
            self.assertAlmostEqual(profiles._polygon_area(vertices), 87.48132344383612, places=7)
        spec = profiles._specification('12')
        self.assertEqual(spec['reference_measurement']['mode'], 1)
        self.assertNotIn('偏移.156', [c['name'] for c in spec['constraints']])
