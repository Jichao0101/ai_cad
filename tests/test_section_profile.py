"""真实样件配置的驱动/参考语义及局部重跑契约。"""
import json
import unittest
import math
import copy
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from ai_cad.steering_wheel import flow, section_profile, checks, runtime


class SectionProfileTests(unittest.TestCase):
    def test_reopened_section_rejects_shift_or_reference_change_even_at_equal_area(self):
        initial=dict(constraint_count=25,profile_geometry_valid=1,area_mm2=42.,width_mm=13.,
                     vertices_mm=[[i,i*i] for i in range(10)],reference_distance_mm=17.)
        verify=section_profile.verify_reopened
        verify(initial,copy.deepcopy(initial),13.)
        for change in (dict(width_mm=14.),dict(area_mm2=43.),dict(reference_distance_mm=14.),
                       dict(vertices_mm=initial['vertices_mm'][::-1]),dict(constraint_count=24),
                       dict(reference_distance_mm=float('nan'))):
            with self.assertRaises(ValueError):
                verify(initial,{**initial,**change},13.)
        bad=dict(initial,profile_geometry_valid=0)
        del bad['area_mm2']
        verify(bad,copy.deepcopy(bad),13.)

    def test_reference_measurement_stays_separate_from_spoke_acceptance(self):
        step=dict(id='section9_profile',operation='section_profile')
        m=dict(width_mm=13.,reference_distance_mm=17.48,reopened_verified=True,
               area_mm2=87.,profile_geometry_valid=1,up_to_date=1)
        record=dict(measurements=m,sha256='a'*64,file='test.CATPart')
        rows=list(checks._section_observations(step,record))
        self.assertEqual([r['actual_mm'] for r in rows if 'actual_mm' in r],[13.,17.48])
        self.assertTrue(all(r['group']=='rim_process' and r['status']=='observed' for r in rows))
        m['reopened_verified']=False
        self.assertFalse(any('actual_mm' in r for r in checks._section_observations(step,record)))

    def test_offset_reopen_checks_frame_and_curve_length(self):
        from ai_cad.steering_wheel import section_offset
        before=dict(axis_data=[0.]*9,curve_length_mm=100.)
        for change in (dict(axis_data=[1.]*9),dict(axis_data=[float('nan')]*9),dict(curve_length_mm=99.)):
            with patch.object(section_offset,'measure',return_value={**before,**change}),self.assertRaises(ValueError):
                section_offset.read_reopened(None,-6.2,before)

    def test_cap_selection_uses_guide_plane_even_at_equal_area(self):
        from ai_cad.steering_wheel import rim_end_sections as ends
        doc=Mock()
        guide=SimpleNamespace(coords=[0,0,0,0,0,5,0,0,10])
        def face(z,name):
            return SimpleNamespace(GeometryName=7,Area=87.48e-6,DisplayName='Selection_RSur:(Face:('+name+'))',
                                   coords=[0,0,z,.00001,0,0,0,.00001,0])
        doc.Part.CreateReferenceFromObject.side_effect=lambda obj:obj
        doc.GetWorkbench.return_value.GetMeasurable.side_effect=lambda obj:obj
        pool=[face(10,'end'),face(0,'start')]
        doc.Selection.Count2=2
        doc.Selection.Item2.side_effect=lambda i:SimpleNamespace(Reference=pool[i-1])
        rib=Mock(Name='Rim9')
        with patch.object(ends,'_values',side_effect=lambda obj,*args:obj.coords):
            for side in ('start','end'):
                ends._end_face(doc,rib,guide,87.48,side)
                self.assertIn('Face:('+side+')',doc.Part.CreateReferenceFromBRepName.call_args.args[0])
            pool[0]=face(0,'other')
            for side in ('start','end'):
                with self.assertRaises(ValueError):
                    ends._end_face(doc,rib,guide,87.48,side)

    def test_end_sections_compare_identity_even_for_equal_areas(self):
        from ai_cad.steering_wheel import rim_end_sections as ends
        before = {f'Rim{clock}_{end}': dict(area_mm2=87.48, perimeter_mm=56.86,
                  face_reference=clock+end, closure_error_mm=0., up_to_date=True,
                  guide_endpoint_mm=[1,2,0],face_center_mm=[3,2,0],plane_normal=[0,0,1])
                  for clock, _, end in ends.ENDS}
        after = copy.deepcopy(before)
        after['Rim9_start']['plane_normal']=[0,0,-1]
        after['Rim9_start']['area_mm2'] += 1e-8
        ends.verify_reopened(before, after)
        after['Rim9_start'], after['Rim9_end'] = after['Rim9_end'], after['Rim9_start']
        with self.assertRaises(ValueError):
            ends.verify_reopened(before, after)
        for key, value in [('face_center_mm',[9,2,0]),('guide_endpoint_mm',[1,2,3]),
                           ('plane_normal',[1,0,0]),('plane_normal',[0,0,0]),
                           ('up_to_date', False), ('area_mm2', 88), ('perimeter_mm', math.nan),
                           ('closure_error_mm', 2e-6), ('face_reference', '9start')]:
            with self.subTest(key=key):
                after = copy.deepcopy(before)
                after['Rim6_start'][key] = value
                with self.assertRaises(ValueError):
                    ends.verify_reopened(before, after)
        after.pop('Rim6_start')
        with self.assertRaises(ValueError):
            ends.verify_reopened(before, after)

    def test_solid_consumers_reject_invalid_or_unproven_profiles_before_mutation(self):
        from ai_cad.steering_wheel import reference_rim, rim_end_sections
        valid = {'profile_geometry_valid': 1, 'area_mm2': 100.0}
        invalid = {'profile_geometry_valid': 0, 'profile_geometry_reason': 'Self-intersecting section profile'}
        for module in (reference_rim, rim_end_sections):
            for clock in ('12', '9', '6'):
                for failed in (invalid, {}):
                    with self.subTest(entry=module.__name__, clock=clock, result=failed):
                        doc = Mock()
                        doc.Part.Bodies.Count = 0
                        doc.Part.HybridBodies.Count = 0
                        doc.Part.IsUpToDate.return_value = True
                        with patch.object(section_profile, 'measure', return_value=failed if clock=='9' else valid), \
                             patch.object(reference_rim.section_pair_profiles, 'measure',
                                          side_effect=lambda document, current: failed if current==clock else valid), \
                             patch.object(reference_rim, 'resolve_object'), \
                             patch.object(reference_rim, 'measure'), \
                             patch.object(reference_rim.sections, 'sweep') as sweep, \
                             patch.object(rim_end_sections, '_end_face'):
                            with self.assertRaisesRegex(ValueError, 'Invalid rim section '+clock):
                                if module is reference_rim:
                                    module.create(doc, {})
                                else:
                                    module.create(doc)
                        doc.Part.Bodies.Add.assert_not_called()
                        doc.Part.HybridBodies.Add.assert_not_called()
                        doc.Part.HybridShapeFactory.AddNewExtract.assert_not_called()
                        sweep.assert_not_called()

    def test_rim_rechecks_each_section_and_guide_before_first_sweep(self):
        from ai_cad.steering_wheel import reference_rim as rim
        profile = dict(profile_geometry_valid=1, width_mm=13., vertices_mm=[[i, i*i] for i in range(10)])
        axis = [0.,0.,0.,1.,0.,0.,0.,1.,0.]
        samples = [0.,1.,2.,0.,1.,1.,0.,1.,0.]
        def record(data):
            return {'measurements':copy.deepcopy(data),'sha256':'current'}
        inputs = {key:record(profile) for key in ('source','profile9','profile12')}
        inputs.update(frame9=record(dict(axis_data=axis)),frame12=record(dict(frame=axis)),
                      frame6=record(dict(frame=axis)),guides=record({'guides':{
                          role:dict(samples_mm=samples,trimmed_length_mm=2.) for _,role in rim.SEGMENTS}}))
        for case in ('ok','width','vertex','frame','direction','length'):
            doc = Mock()
            doc.Part.Bodies.Count = 0
            doc.GetWorkbench.return_value.GetMeasurable.return_value.Length = 2.
            expected = copy.deepcopy(inputs)
            if case=='width': expected['profile9']['measurements']['width_mm'] = 14.
            if case=='vertex': expected['source']['measurements']['vertices_mm'][9][0] += .01
            if case=='frame': expected['frame12']['measurements']['frame'][0] = 1.
            if case=='direction': expected['guides']['measurements']['guides']['six']['samples_mm'] = samples[6:]+samples[3:6]+samples[:3]
            if case=='length': expected['guides']['measurements']['guides']['nine']['trimmed_length_mm'] = 3.
            with self.subTest(case=case), patch.object(rim, 'resolve_object'), patch.object(
                    section_profile,'measure',return_value=profile), patch.object(
                    rim.section_pair_profiles,'measure',return_value=profile), patch.object(
                    rim,'measure',return_value={}), patch.object(rim.sections,'sweep') as sweep, patch.object(
                    rim.cad_frame,'read',return_value=axis), patch.object(rim.rim_guides,'_values',return_value=samples):
                if case=='ok':
                    result = rim.create(doc,expected)
                    self.assertEqual(set(result['input_readback']),{'9','12','6'})
                    self.assertEqual(set(result['input_sha256']),set(inputs))
                    self.assertEqual(sweep.call_count,3)
                else:
                    with self.assertRaises(ValueError):
                        rim.create(doc,expected)
                    doc.Part.Bodies.Add.assert_not_called()
                    sweep.assert_not_called()

    def test_width_must_match_request_before_saving_profile(self):
        from ai_cad.steering_wheel import cad_execution as cad
        from contextlib import nullcontext
        with tempfile.TemporaryDirectory() as directory, patch.object(cad.cad_session,'connect'), patch.object(
                cad,'acquire_document',return_value=nullcontext(Mock())), patch.object(cad,'save_document') as save:
            folder = Path(directory)
            source = folder/'basis.CATPart'
            source.write_bytes(b'profile')
            inputs = {'source':{'file':source.name,'sha256':runtime.digest(source)}}
            for clock in ('9','12','6'):
                operation = 'section_profile' if clock=='9' else 'section_pair_profiles'
                params = {'width_mm':14., **({'surface_path':[]} if clock=='9' else {'clock':clock})}
                with self.subTest(clock=clock), patch.object(getattr(cad,operation),
                        'build' if clock=='9' else 'create',return_value={'width_mm':13.}):
                    with self.assertRaisesRegex(ValueError,'宽度'):
                        cad.execute(folder,{'operation':operation,'id':clock},params,inputs,folder/clock)
                    save.assert_not_called()

    def test_rim_workflows_require_all_same_run_records_before_cad(self):
        for name in ('reference_rim_guides','reference_rim_baffle','reference_generated_armature'):
            definition = runtime.read(Path(section_profile.__file__).parent/'workflows'/(name+'_flow.json'))
            step = next(s for s in flow.ordered_steps(definition) if s['operation']=='reference_rim')
            self.assertEqual(set(step['inputs'].values()),{'section6_profile_part','section9_profile_part',
                'section12_profile_part','section9_offset_part','section12_offsets_part','section6_offsets_part','rim_guides_part'})
            with tempfile.TemporaryDirectory() as directory:
                folder = Path(directory)
                state = {'outputs':{}}
                for key in step['inputs'].values():
                    path = folder/key
                    path.write_text(key)
                    state['outputs'][key] = {'file':key,'sha256':runtime.digest(path)}
                self.assertEqual(len(runtime._stage_inputs(folder,state,step)),7)
                for key in step['inputs'].values():
                    (folder/key).write_text('changed')
                    with self.assertRaisesRegex(ValueError,'版本不符'):
                        runtime._stage_inputs(folder,state,step)
                    (folder/key).write_text(key)

    def test_nine_oclock_measure_reports_closed_self_intersecting_profile(self):
        # 十条边首尾连接、宽度读回相符，仍存在非相邻边交叉且鞋带面积非零。
        vertices = [[0,0],[3,3],[0,3],[2,0],[2,-1],[1,-1],[0,-1],[-1,-1],[-1,0],[-.5,0]]
        shoelace = abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(vertices,vertices[1:]+vertices[:1])))/2
        self.assertGreater(shoelace,0)
        lines = [SimpleNamespace(StartPoint=a, EndPoint=b) for a,b in zip(vertices,vertices[1:]+vertices[:1])]
        sketch = Mock()
        sketch.Constraints.Count = 25
        def constraint(key):
            if isinstance(key,int):
                return SimpleNamespace(Status=0)
            positions = {'偏移.160':173., '偏移.164':97.}
            return SimpleNamespace(Mode=0 if key in positions else 1,
                Dimension=SimpleNamespace(Value=positions.get(key,math.dist(vertices[0],vertices[3]))))
        sketch.Constraints.Item.side_effect = constraint
        geometry = {i:line for i,line in enumerate(lines,4)}
        geometry[1] = SimpleNamespace(StartPoint=[-200,97],EndPoint=[-150,97])
        geometry[2] = SimpleNamespace(StartPoint=[-173,100],EndPoint=[-173,80])
        sketch.GeometricElements.Item.side_effect = lambda name: geometry[int(name.rsplit('.',1)[1])]
        document = Mock()
        document.Part.HybridBodies.Item.return_value.HybridSketches.Item.return_value = sketch
        document.Part.IsUpToDate.return_value = True
        with patch.object(section_profile,'_coordinates',side_effect=lambda point:point):
            result = section_profile.measure(document)
        self.assertEqual(result['profile_geometry_valid'], 0)
        self.assertNotIn('area_mm2', result)
        self.assertIn('Self-intersecting', result['profile_geometry_reason'])
        definition = json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        step = next(step for step in definition['steps'] if step['id']=='section9_profile')
        evaluated=checks.evaluate(step,result)
        self.assertFalse(all(item['passed'] for item in evaluated))
        invalid=next(item for item in evaluated if not item['passed'])
        self.assertEqual(invalid['code'],'self_intersection')
        from clients.plugin_panel import report_text
        rendered=report_text([{'step':step['id'],'passed':False,'results':evaluated}])
        self.assertIn('截面存在非相邻边交叉',rendered)
        self.assertIn('依据：',rendered)
        document.Part.IsUpToDate.return_value = False
        with patch.object(section_profile,'_coordinates',side_effect=lambda point:point):
            with self.assertRaisesRegex(ValueError,'readback'):
                section_profile.measure(document)

    def test_missing_or_nonfinite_coordinates_remain_technical_errors(self):
        for vertices in ([], [[0,0],[1,0],[float('nan'),1]], [[0,0],[1,0],[0]]):
            with self.subTest(vertices=vertices), self.assertRaises(ValueError):
                section_profile._polygon_measurement(vertices)

    def test_geometry_failure_retains_upstream_and_resumes_same_run(self):
        definition = json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        profile = copy.deepcopy(next(s for s in definition['steps'] if s['id']=='section9_profile'))
        profile['inputs']={'source':'basis'}
        profile['parameters']['width_mm']={'parameter':'width'}
        profile.pop('requires_confirmation',None)
        definition = {'max_attempts':3, 'parameters':{'width':{'default':1,'minimum':0.1,'maximum':3}}, 'steps':[
            {'id':'upstream','operation':'datum','inputs':{},'parameters':{},'output':'basis'}, profile,
            {'id':'downstream','operation':'datum','inputs':{'source':profile['output']},'parameters':{},'output':'final'}]}
        calls=[]
        def execute(folder,step,parameters,inputs,path):
            calls.append(step['id']);path=path.with_suffix('.json');path.write_text('{}')
            measured={}
            if step['id']==profile['id']:
                vertices = [[0,0],[3,3],[0,3],[2,0]] if parameters['width_mm']==1 else [[0,0],[2,0],[2,2],[0,2]]
                measured={'up_to_date':1, **section_profile._polygon_measurement(vertices)}
            return path,measured
        with tempfile.TemporaryDirectory() as root, patch.object(runtime.cad_execution,'execute',side_effect=execute):
            folder,state=runtime.start(definition,{},root)
            self.assertEqual(state['status'],'check_failed')
            basis=copy.deepcopy(state['outputs']['basis'])
            failed_report=state['check_reports'][profile['id']]['file']
            state=runtime.resume(folder,state['revision'],{'width':2})
            self.assertEqual(state['status'],'completed')
            self.assertEqual(calls,['upstream',profile['id'],profile['id'],'downstream'])
            self.assertEqual(state['outputs']['basis'],basis)
            self.assertTrue((folder/failed_report).exists())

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
