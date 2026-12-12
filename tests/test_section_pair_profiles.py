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
               'geometry':{'alias':f'Offset{i}','type':'2DOffsetCurve'},'corner_type':1,'internal_value':sign*6.7/1000}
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

    def test_reopened_offsets_use_current_sketch_references_frame_and_signed_values(self):
        import copy
        from ai_cad.steering_wheel import checks
        from ai_cad.engineering_report import summary_lines
        for clock in ('12','6'):
            parameters = {'clock':clock,'axis_path':[{}]}
            if clock=='12':
                parameters['wrap_layers_mm'] = dict(leather=1.2,mat=2.,foam=3.)
            else:
                parameters['offsets_mm'] = [4,-3,2,-1,2]
            values = section_pair_offsets.validate(parameters)
            rows = [{'record':'offset','sketch':{'alias':f'Section{clock}Offsets'},
                     'reference':{'alias':f'Section{clock}Source{i}_Projection'},
                     'geometry':{'alias':f'Offset{i}','type':'2DOffsetCurve'},
                     'corner_type':1,'internal_value':value/1000}
                    for i,value in enumerate(values,1)]
            document, sketch = Mock(), Mock()
            spa = document.GetWorkbench.return_value.GetMeasurable.return_value
            spa.Length = 10.
            spa.GetMinimumDistance.return_value = 6.2
            with patch.object(section_pair_offsets,'_sources',return_value=([],{})), patch.object(
                    section_pair_offsets,'resolve_object',return_value=sketch), patch.object(
                    section_pair_offsets.cad_frame,'read',return_value=[0.]*9) as frame, patch.object(
                    section_pair_offsets.native_bridge,'read_offsets') as native:
                before = section_pair_offsets._measure(document, sketch, rows, parameters, {})
                def reopened(records):
                    native.return_value = [{'record':'offset','sketch':{'alias':'Other'}}]+records
                    return section_pair_offsets.read_reopened(document,parameters,Path('read'),{},before)
                after = reopened(rows[::-1])
                self.assertTrue(after['reopened_verified'])
                self.assertEqual(after['curves'],before['curves'])
                state = {'flow':{'engineering_checks':['Q04','Q05'],'steps':[{
                    'operation':'section_pair_offsets','id':'offset','output':'o','parameters':parameters}]},
                    'outputs':{'o':{'measurements':after,'file':'test.CATPart','sha256':'h'}},
                    'run_id':'test','revision':1}
                report = checks.engineering_report(state)
                self.assertEqual(report['ds_status'],'not_evaluated')
                self.assertEqual(sum('保存重开后' in line for line in summary_lines(report)),1)
                del after['reopened_verified']
                self.assertFalse(any('保存重开后' in line for line in summary_lines(checks.engineering_report(state))))
                for key, value in [('internal_value',-rows[0]['internal_value']),('internal_value',float('nan')),
                                   ('reference',rows[1]['reference']),('geometry',rows[1]['geometry']),
                                   ('geometry',dict(rows[0]['geometry'],alias='Other')),('corner_type',2)]:
                    altered = copy.deepcopy(rows)
                    altered[0][key] = value
                    with self.subTest(clock=clock,key=key),self.assertRaises(ValueError):
                        reopened(altered)
                with self.assertRaises(ValueError):
                    reopened(rows[:-1])
                frame.return_value = [1.]*9
                with self.assertRaisesRegex(ValueError,'轴系'):
                    reopened(rows)
                frame.return_value = [0.]*9
                spa.Length = 11.
                with self.assertRaisesRegex(ValueError,'长度'):
                    reopened(rows)

    def test_offset_execution_closes_saved_copy_before_native_read_and_releases_on_error(self):
        import hashlib
        import tempfile
        from ai_cad.steering_wheel import cad_execution
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            path = folder/'out.CATPart'
            (folder/'basis.CATPart').write_bytes(b'basis')
            app = Mock()
            first, second = Mock(FullName=str(path)), Mock(FullName=str(path))
            first.Save.side_effect = lambda:path.write_bytes(b'updated')
            app.Documents.Open.side_effect = [first,second]
            def verify(doc,params,target,curves,before):
                first.Close.assert_called_once()
                self.assertIs(doc,second)
                self.assertEqual(path.read_bytes(),b'updated')
                self.assertEqual(target,folder/'out.native'/'reopened')
                raise ValueError('offset mismatch')
            with patch.object(cad_execution.cad_session,'connect',return_value=app), patch.object(
                    section_pair_offsets.section_sources,'source_snapshot',return_value={}), patch.object(
                    section_pair_offsets,'create',return_value={}), patch.object(
                    section_pair_offsets,'read_reopened',side_effect=verify):
                with self.assertRaisesRegex(ValueError,'offset mismatch'):
                    cad_execution.execute(folder,{'operation':'section_pair_offsets'},
                        {'clock':'12','axis_path':[{}],'wrap_layers_mm':dict(leather=1,mat=2,foam=3)},
                        {'source':{'file':'basis.CATPart','sha256':hashlib.sha256(b'basis').hexdigest()}},path)
            second.Close.assert_called_once()
            second.Save.assert_not_called()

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
