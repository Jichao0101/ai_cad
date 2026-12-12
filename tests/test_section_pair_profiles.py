import unittest
import json
from pathlib import Path
from unittest.mock import Mock, patch

from ai_cad.steering_wheel import section_pair_profiles as profiles
from ai_cad.steering_wheel import flow, section_pair_offsets, section_profile


class SectionPairProfileTests(unittest.TestCase):
    def test_derived_offsets_reach_native_commands_and_report(self):
        document=Mock();document.Part.HybridBodies.Count=0
        sketch=document.Part.HybridBodies.Add.return_value.HybridSketches.Add.return_value
        source=[Mock() for _ in range(5)]
        for index,obj in enumerate(source,1):obj.Name=f'Section12Source{index}'
        rows=[{'record':'offset','sketch':{'alias':'Section12Offsets'},
               'reference':{'alias':f'Section12Source{i}_Projection'},
               'geometry':{'alias':f'Offset{i}'},'internal_value':sign*6.7/1000}
              for i,sign in enumerate([-1,-1,-1,-1,1],1)]
        document.GetWorkbench.return_value.GetMeasurable.return_value.Length=10.
        curves = json.loads((Path(__file__).parent/'fixtures/section_sources_sample.json').read_text(encoding='utf8'))['curves']
        with patch.object(section_pair_offsets.section_sources,'measure_curves',return_value=curves), patch.object(section_pair_offsets,'resolve_object',side_effect=[Mock(),*source]), patch.object(
                section_pair_offsets.native_bridge,'create_internal_section_offset',return_value=rows) as native, patch.object(
                section_pair_offsets.cad_frame,'read',return_value=[]), patch.object(
                section_pair_offsets,'measure_distances',return_value={'status':'measured'}) as measure:
            result=section_pair_offsets.create(document,{'clock':'12','axis_path':[{}],
                'wrap_layers_mm':{'leather':1.2,'mat':2.,'foam':3.5}},Path('fixture'),curves)
        self.assertEqual([call.kwargs['offset_mm'] for call in native.call_args_list],[-6.7]*4+[6.7])
        measure.assert_called_once_with(document,sketch,rows)
        self.assertEqual(result['q04_measurement']['configuration']['total_mm'],6.7)
        self.assertEqual(result['q04_measurement']['signed_offsets_mm'],[-6.7]*4+[6.7])
        self.assertEqual(result['q04_measurement']['configuration']['business_applicability'],'not_confirmed')

    def test_wrap_layer_change_derives_offsets_and_invalidates_consumers(self):
        for name in ('reference_rim_guides_flow.json','reference_rim_baffle_flow.json','reference_generated_armature_flow.json'):
            definition=json.loads((Path(profiles.__file__).parent/'workflows'/name).read_text(encoding='utf-8'))
            steps=flow.ordered_steps(definition)
            index=next(i for i,s in enumerate(steps) if s['id']=='section12_offsets')
            defaults={key:value['default'] for key,value in definition['parameters'].items()}
            spec=flow.resolve(steps[index]['parameters'],defaults)
            self.assertEqual(section_pair_offsets.validate(spec),[-6.2]*4+[6.2])
            defaults['section12_foam_mm']=3.5  # 技术改参，不是业务许可范围。
            spec=flow.resolve(steps[index]['parameters'],defaults)
            self.assertEqual(section_pair_offsets.validate(spec),[-6.7]*4+[6.7])
            plan=flow.rebuild_plan(definition,{'section12_foam_mm'},[s['id'] for s in steps])
            self.assertEqual(plan['retained'],[s['id'] for s in steps[:index]])
            self.assertEqual(plan['execute'],[s['id'] for s in steps[index:]])
        for layers in ({'leather':1.2,'mat':2}, {'leather':True,'mat':2,'foam':3},
                       {'leather':-1,'mat':2,'foam':3}, {'leather':0,'mat':0,'foam':0},
                       {'leather':float('inf'),'mat':2,'foam':3}):
            with self.subTest(layers=layers),self.assertRaises(ValueError):
                section_pair_offsets.validate({'clock':'12','axis_path':[{}],'wrap_layers_mm':layers})
        with self.assertRaises(ValueError):
            section_pair_offsets.validate({'clock':'12','axis_path':[{}],'offsets_mm':[-6.2]*4+[6.2]})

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
            section_profile._polygon_area([[0,0],[3,3],[0,3],[2,0]])

    def test_concave_profile_is_allowed(self):
        self.assertEqual(section_profile._polygon_area([[0,0],[4,0],[4,4],[2,2],[0,4]]), 12)

    def test_source_contours_and_reference_dimension(self):
        for clock in ('12','6'):
            spec = profiles._specification(clock)
            vertices = [spec['points'][name] for name in spec['cycle_points']]
            self.assertAlmostEqual(section_profile._polygon_area(vertices), 87.48132344383612, places=7)
        spec = profiles._specification('12')
        self.assertEqual(spec['reference_measurement']['mode'], 1)
        self.assertNotIn('偏移.156', [c['name'] for c in spec['constraints']])
