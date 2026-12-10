"""真实样件配置的驱动/参考语义及局部重跑契约。"""
import json
import unittest
import math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from ai_cad.steering_wheel import flow, section_profile


class SectionProfileTests(unittest.TestCase):
    def test_nine_oclock_measure_rejects_closed_self_intersecting_profile(self):
        # 十条边首尾连接、宽度读回相符，仍存在非相邻边交叉且鞋带面积非零。
        vertices = [[0,0],[3,3],[0,3],[2,0],[2,-1],[1,-1],[0,-1],[-1,-1],[-1,0],[-.5,0]]
        shoelace = abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(vertices,vertices[1:]+vertices[:1])))/2
        self.assertGreater(shoelace,0)
        lines = [SimpleNamespace(StartPoint=a, EndPoint=b) for a,b in zip(vertices,vertices[1:]+vertices[:1])]
        sketch = Mock()
        sketch.Constraints.Count = 25
        sketch.Constraints.Item.side_effect = lambda key: (SimpleNamespace(Status=0) if isinstance(key,int)
            else SimpleNamespace(Dimension=SimpleNamespace(Value=math.dist(vertices[0],vertices[3]))))
        sketch.GeometricElements.Item.side_effect = lambda name: lines[int(name.rsplit('.',1)[1])-4]
        document = Mock()
        document.Part.HybridBodies.Item.return_value.HybridSketches.Item.return_value = sketch
        document.Part.IsUpToDate.return_value = True
        with patch.object(section_profile,'_coordinates',side_effect=lambda point:point):
            with self.assertRaisesRegex(ValueError,'Self-intersecting'):
                section_profile.measure(document)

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
