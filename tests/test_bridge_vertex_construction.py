"""真实生成定位段引用夹具：构造关系识别不能依赖样件坐标或自动编号。"""
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from ai_cad.steering_wheel import reference_spoke_bridges as bridges


class VertexConstructionTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).parents[1]
        self.fixture = json.loads((root/'tests/fixtures/bridge_locator_vertices.json').read_text(encoding='utf-8'))
        workflow = json.loads((root/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        self.groups = next(s for s in workflow['steps'] if s['id']=='spoke_bridges')['parameters']['groups']

    def test_all_twenty_four_connections_select_expected_current_vertices(self):
        expected = [[[3,5,8,11,7,1],[3,4,9,11,7,0]],[[2,5,8,10,6,1],[35,39,8,12,45,23]]]
        for gi,group in enumerate(self.groups):
            for si,spline in enumerate(group['splines']):
                for pi,point in enumerate(spline['points']):
                    records = self.fixture['bodies'][point['body']]
                    vertices = [(SimpleNamespace(DisplayName=v['reference']),v['position_mm']) for v in records]
                    selected = bridges._select_vertex(vertices,point['vertex_construction'])
                    self.assertEqual(selected[1],records[expected[gi][pi][si]]['position_mm'])
                    self.assertNotIn('position_mm',point)

    def test_host_renumbering_and_position_change_do_not_change_identity(self):
        point = self.groups[0]['splines'][0]['points'][0]
        records = self.fixture['bodies'][point['body']]
        vertices = [(SimpleNamespace(DisplayName=re.sub(r'(Pad|Sketch|Rib)\.(\d+)',
                     lambda m:m[1]+'.'+str(int(m[2])+200),v['reference'])),
                     [x+500 for x in v['position_mm']]) for v in records]
        selected = bridges._select_vertex(vertices,point['vertex_construction'])
        self.assertEqual(selected[1],[x+500 for x in records[3]['position_mm']])

    def test_missing_or_split_vertex_has_no_nearest_point_fallback(self):
        point = self.groups[0]['splines'][0]['points'][0]
        records = self.fixture['bodies'][point['body']]
        target = (SimpleNamespace(DisplayName=records[3]['reference']),records[3]['position_mm'])
        for vertices in ([],[target,target]):
            with self.assertRaisesRegex(ValueError,'missing or ambiguous'):
                bridges._select_vertex(vertices,point['vertex_construction'])
