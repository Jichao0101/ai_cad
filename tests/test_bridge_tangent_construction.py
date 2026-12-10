"""已生成定位段的真实邻接关系；测试刚体变换和采样方向不改变切向支撑身份。"""
import json
import math
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from ai_cad.steering_wheel import reference_spoke_bridges as bridges


class TangentConstructionTests(unittest.TestCase):
    def test_twenty_four_supports_survive_rotation_translation_and_reversed_sampling(self):
        root = Path(__file__).parents[1]
        data = json.loads((root/'tests/fixtures/bridge_locator_topology.json').read_text(encoding='utf-8'))
        workflow = json.loads((root/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        groups = next(s for s in workflow['steps'] if s['id']=='spoke_bridges')['parameters']['groups']
        for transformed in (False, True):
            def transform(values):
                return [v for i in range(0, len(values), 3) for v in
                        ([-values[i+1]+300, values[i+2]-200, -values[i]+100] if transformed else values[i:i+3])]
            def reference(name):
                if transformed:
                    name = re.sub(r'(Pad|Sketch|Rib)\.(\d+)', lambda m:m[1]+'.'+str(int(m[2])+200), name)
                return SimpleNamespace(DisplayName=name)
            for target in data['expected_supports']:
                gi, si, pi = target['index'];point=groups[gi]['splines'][si]['points'][pi]
                body=data['bodies'][point['body']]
                vertices=[(reference(v['reference']), transform(v['values'])) for v in body['CGMVertex']]
                edges=[]
                for edge in body['CGMEdge']:
                    values=transform(edge['values'])
                    if transformed: values=values[6:]+values[3:6]+values[:3]
                    edges.append((reference(edge['reference']),values))
                _, position=bridges._select_vertex(vertices,point['vertex_construction'])
                support, direction=bridges._select_tangent(edges,position,point['tangent_construction'],point['tangent_interior_sense'])
                self.assertEqual(support.DisplayName,reference(target['edge_reference']).DisplayName)
                self.assertGreater(math.sqrt(sum(v*v for v in direction)),0)
                self.assertNotIn('curve_samples_mm',point)
                self.assertNotIn('spline_tangent',point)

    def test_missing_ambiguous_closed_and_degenerate_supports_are_rejected(self):
        ref=SimpleNamespace(DisplayName='Brp:(Pad.1;3:(Brp:(Sketch.2;1)))')
        construction=bridges._vertex_construction(ref.DisplayName)
        edge=(ref,[0,0,0,1,0,0,2,0,0])
        for edges in ([],[edge,edge],[(ref,[0,0,0,1,0,0,0,0,0])],[(ref,[0,0,0,0,0,0,2,0,0])]):
            with self.assertRaises(ValueError):
                bridges._select_tangent(edges,[0,0,0],construction,1)
        for sense in (0,True,2):
            with self.assertRaises(ValueError):bridges._select_tangent([edge],[0,0,0],construction,sense)
        self.assertEqual(bridges._select_tangent([edge],[0,0,0],construction,-1)[1],[-1,0,0])
