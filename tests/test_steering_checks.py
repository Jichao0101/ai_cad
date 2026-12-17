"""多项检查规则、测量错误及可追溯报告。"""
import copy,tempfile,unittest
from pathlib import Path
from ai_cad.steering_wheel import checks,runtime
from unittest.mock import Mock, patch
from ai_cad.steering_wheel import section_pair_offsets


class CheckTests(unittest.TestCase):
    def test_local_growth_changes_length_and_filters_infeasible_volume(self):
        from ai_cad.steering_wheel.middle_search import growth_candidates,select_position
        limits={'A面':.9,'开关包络':1e-5}
        anchor=dict(u_mm=130,v_mm=64,A面=1.,开关包络=.2,volume_mm3=100.)
        spec=dict(length_mm=25.,angle_deg=45.,wall_1_mm=4.,wall_2_mm=4.)
        candidates=list(growth_candidates(anchor,spec))
        self.assertEqual(len(candidates),8)
        self.assertEqual(candidates[0][:2],(130.,64.))
        self.assertEqual(max(c[-1] for c in candidates),29.)
        good=dict(anchor,volume_mm3=101.,bridge_supports='verified')
        bad=[dict(good,volume_mm3=102.,开关包络=0),dict(good,volume_mm3=105.,bridge_supports='unavailable')]
        self.assertIs(select_position(anchor,[good,*bad],limits,'volume_mm3'),good)

    def test_middle_priority_never_overrides_lower_bounds_or_bridge_references(self):
        from ai_cad.steering_wheel.middle_search import select_position
        from ai_cad.parameter_intent import middle_requirements
        from ai_cad.steering_wheel.flow import ParameterPolicyError
        limits={'A面':1,'开关包络':2}
        initial={'A面':0.9,'开关包络':3}
        a={'A面':2,'开关包络':2.5,'bridge_supports':'verified'}
        b={'A面':1,'开关包络':3,'bridge_supports':'verified'}
        bad={'A面':4,'开关包络':5,'bridge_supports':'unavailable'}
        self.assertIs(select_position(initial,[b,bad,a],limits,'A面'),a)
        self.assertIs(select_position(initial,[a,bad,b],limits,'开关包络'),b)
        self.assertIsNone(select_position(initial,[bad],limits,'A面'))
        self.assertIs(select_position(a,[dict(a,A面=2.00000001)],limits,'A面'),a)
        self.assertEqual(middle_requirements('优先增大中间段到开关包络的最小间距')[1],'开关包络')
        with self.assertRaises(ParameterPolicyError):
            middle_requirements('优先增大中间段到A面的最小间距，优先增大中间段到开关包络的最小间距')

    def test_middle_wall_frame_and_bounded_translation(self):
        from ai_cad.steering_wheel import middle_search as search
        frame=[1,2,3,0,1,0,0,0,1]
        hit=search.wall_location(frame,[8,7,7],[0,0],[10,0])
        self.assertEqual(hit,dict(along_mm=5,normal_mm=4,length_mm=10,plane_offset_mm=7))
        spec=dict(wall_1_mm=4,wall_2_mm=4,position_u_mm=10,position_v_mm=10,angle_deg=30)
        trials=list(search.candidates(hit,spec,2))
        self.assertEqual(len(trials),4)
        self.assertAlmostEqual(trials[-1][0],11)
        self.assertAlmostEqual(trials[-1][1],10-3**.5)
        for invalid in [dict(hit,along_mm=0),dict(hit,normal_mm=0),dict(hit,along_mm=11)]:
            self.assertEqual(list(search.candidates(invalid,spec,2)),[])
        self.assertEqual(list(search.candidates(hit,spec,0)),[])
        self.assertEqual(list(search.candidates(hit,dict(spec,wall_2_mm=5),2)),[])
        with self.assertRaises(ValueError):
            search.wall_location(frame,[8,7,7],[0,0],[0,0])

    def test_middle_search_without_measured_contact_never_touches_cad(self):
        from ai_cad.steering_wheel import middle_search
        app=Mock()
        targets={'A面':dict(status='measured',minimum_distance_mm=2),
                 '开关包络':dict(status='measured',minimum_distance_mm=1)}
        for status in ('not_applicable','missing_measurement'):
            r=middle_search.evaluate(app,None,None,None,{},dict(targets=targets))
            self.assertEqual(r['status'],status)
            self.assertFalse(r['applied'])
            self.assertEqual(r['trials'],[])
            targets['A面']['status']='not_executed'
        self.assertFalse(app.mock_calls)

    def test_middle_clearance_is_bound_to_current_objects_and_not_ds(self):
        from ai_cad.steering_wheel import clearance
        from ai_cad.engineering_report import observation_lines
        doc,other=Mock(),Mock()
        switch=dict(file='switch.CATPart',sha256='input',input_manifest={'objects':{'开关包络':['role']}})
        spec={'switch_binding':'开关包络','middle':{'boundary':{'surface_path':['A']}}}
        pair=dict(minimum_distance_mm=0,first_point_mm=[1,2,3],second_point_mm=[1,2,3])
        with patch.object(clearance,'acquire_document') as opened, patch.object(
                clearance,'measure_open',side_effect=[RuntimeError('missing'),pair]) as measure:
            opened.return_value.__enter__.return_value=other
            data=clearance.middle_clearances(Mock(),doc,Path.cwd(),{'switch':switch},spec)
            self.assertEqual(measure.call_args_list[0].args[0],(doc,doc))
            self.assertEqual(measure.call_args_list[1].args[0],(doc,other))
            self.assertEqual(measure.call_args_list[1].args[1][1],['role'])
        step=dict(id='spoke_locators',operation='reference_spoke_locators',output='part')
        record=dict(sha256='current',measurements={'middle_clearances':data})
        state=dict(run_id='trial',revision=2,flow=dict(steps=[step],engineering_checks=['Q02']),outputs={'part':record})
        report=checks.engineering_report(state)
        rows=report['observations']
        self.assertEqual([o['status'] for o in rows],['not_executed','pending'])
        self.assertEqual(rows[1]['switch_sha256'],'input')
        self.assertEqual(rows[1]['sha256'],'current')
        lines=''.join(observation_lines(rows))
        self.assertIn('A面的最小距离 未测得',lines)
        self.assertIn('接触和穿透',lines)
        self.assertIn('辐条中间段最近点',lines)
        self.assertEqual(report['passed'],0)
        state['outputs'].clear()
        self.assertEqual(checks.engineering_report(state)['observations'],[])

    def test_q04_distances_keep_failures_and_do_not_accept_ds(self):
        doc=Mock();sketch=Mock()
        doc.GetWorkbench.return_value.GetMeasurable.return_value.GetMinimumDistance.side_effect=[6.1,6.2,6.3,float('nan'),RuntimeError('measurement unavailable')]
        rows=[{'reference':{'alias':f'projection{i}'},'geometry':{'alias':f'offset{i}'}} for i in range(5)]
        measured=section_pair_offsets.measure_distances(doc,sketch,rows)
        self.assertEqual(measured['status'],'not_executed')
        self.assertEqual([r.get('minimum_distance_mm') for r in measured['curves']],[6.1,6.2,6.3,None,None])
        self.assertIn('measurement unavailable',measured['curves'][4]['reason'])
        state={'flow':{'engineering_checks':['Q04'],'steps':[{'id':'offsets','operation':'section_pair_offsets','output':'offsets'}]},
               'run_id':'fixture','revision':1,'outputs':{'offsets':{'file':'offsets.CATPart','sha256':'hash',
               'measurements':{'q04_measurement':measured}}}}
        report=checks.engineering_report(state)
        self.assertEqual(report['ds_status'],'not_evaluated')
        self.assertEqual(report['results'][0]['measurement_evidence'][0]['measurement'],measured)
        state['outputs']={}
        self.assertEqual(checks.engineering_report(state)['results'][0]['measurement_evidence'],[])

    def test_interface_rebuild_switches_the_baffle_evidence_and_never_falls_back(self):
        state={'flow':{'engineering_checks':['Q06','Q03'],'steps':[
            dict(id='solid',operation='reference_baffle_solid',output='before'),
            dict(id='locators',operation='reference_spoke_locators',inputs={'source':'assembly'},output='after')]},
            'run_id':'fixture','revision':1,'outputs':{
               'before':dict(file='before',sha256='before',measurements={
                   'q06_measurement':dict(status='measured',cap_separation_mm=8.4,technical_consistency=True),
                   'q03_planar_observation':dict(status='measured')}),
               'assembly':dict(design_decision={'baffle_recheck':{'thickness_mm':8.4}}),
               'after':dict(file='after',sha256='after',measurements={})}}
        def results():
            return checks.engineering_report(state)['results']
        q06,q03=results()
        self.assertEqual(q06['status'],'not_executed')
        self.assertEqual(q03['planar_evidence'],[])
        state['outputs']['after']['measurements']['q06_measurement']=dict(
            status='measured',cap_separation_mm=9.0,technical_consistency=True)
        q06=results()[0]
        self.assertEqual(q06['status'],'failed')
        self.assertEqual(q06['measurement_evidence'][0]['sha256'],'after')
        step=state['flow']['steps'][1]
        readback=dict(state['outputs']['after']['measurements'],reopened_baffle_width_mm=60)
        self.assertFalse(checks.evaluate(step,readback)[0]['passed'])
        readback['q06_measurement']['technical_consistency']=False
        with self.assertRaises(ValueError):
            checks.evaluate(step,readback)
        del state['outputs']['after']
        self.assertEqual(results()[0]['measurement_evidence'][0]['sha256'],'before')

    def test_q06_partial_geometry_evidence_is_invalidated_with_output(self):
        state={'flow':{'engineering_checks':['Q06'],'steps':[{'id':'solid','operation':'reference_baffle_solid','output':'baffle'}]},
               'run_id':'fixture','revision':1,'outputs':{'baffle':{'file':'solid.CATPart','sha256':'actual-file-hash',
               'measurements':{'q06_measurement':{'status':'measured','cap_separation_mm':8.4,'technical_consistency':True}}}}}
        result=checks.engineering_report(state)['results'][0]
        self.assertEqual(result['status'],'partial')
        self.assertEqual(result['measurement_status'],'measured')
        self.assertEqual(result['measurement_evidence'][0]['sha256'],'actual-file-hash')
        state['outputs']={}
        result=checks.engineering_report(state)['results'][0]
        self.assertEqual(result['measurement_status'],'not_executed')
        self.assertEqual(result['measurement_evidence'],[])

    def test_q04_gate_uses_actual_signed_offsets_not_configuration(self):
        step={'engineering_rules':['Q04.signed_offsets']}
        measured={'q04_measurement':{'signed_offsets_mm':[-6.2]*4+[6.2],
                                    'configuration':{'signed_offsets_mm':[-6.7]*4+[6.7]}}}
        self.assertTrue(all(r['passed'] for r in checks.evaluate(step,measured)))
        measured['q04_measurement']['signed_offsets_mm'][1]=6.2
        results=checks.evaluate(step,measured)
        self.assertEqual([r['id'] for r in results if not r['passed']],['Q04.offset_2'])
        measured['q04_measurement']['signed_offsets_mm']=[-6.7]*4+[6.7]
        self.assertTrue(all(not r['passed'] for r in checks.evaluate(step,measured)))
        for invalid in ([],[6.2]*4,[float('nan')]*5,[True]*5):
            measured['q04_measurement']['signed_offsets_mm']=invalid
            with self.assertRaisesRegex(ValueError,'Missing or invalid measurement'):
                checks.evaluate(step,measured)

    def test_q06_table_target_is_not_replaced_by_requested_thickness(self):
        state={'flow':{'engineering_checks':['Q06'],'steps':[{'id':'solid','operation':'reference_baffle_solid','output':'baffle'}]},
               'run_id':'fixture','revision':1,'outputs':{'baffle':{'file':'solid.CATPart','sha256':'hash',
               'measurements':{'q06_measurement':{'status':'measured','cap_separation_mm':9.0,
               'expected_thickness_mm':9.0,'technical_consistency':True}}}}}
        report=checks.engineering_report(state)
        rule=report['results'][0]['rule_results'][0]
        self.assertEqual(rule['status'],'failed')
        self.assertEqual(report['failed'],1)
        self.assertEqual(report['rule_counts'],{'passed':0,'failed':1,'not_executed':0})
        self.assertEqual(rule['target_mm'],8.4)
        self.assertAlmostEqual(rule['deviation_mm'],0.6)
        self.assertEqual(report['ds_status'],'not_evaluated')
        for value,status in [(8.4,'passed'),(8.4+1e-10,'passed'),(float('nan'),'not_executed'),(True,'not_executed'),(None,'not_executed')]:
            state['outputs']['baffle']['measurements']['q06_measurement']['cap_separation_mm']=value
            self.assertEqual(checks.engineering_report(state)['results'][0]['rule_results'][0]['status'],status)
        state['outputs']={}
        self.assertEqual(checks.engineering_report(state)['results'][0]['rule_results'][0]['status'],'not_executed')

    def test_q06_gate_stops_downstream_and_resumes_only_affected_branch(self):
        definition=runtime.read(Path(__file__).parent/'fixtures/steering_baffle_flow.json')
        step=definition['steps'][1];step.pop('checks');step['engineering_rules']=['Q06.baffle_thickness']
        definition['steps'].append({'id':'downstream','operation':'datum','inputs':{'source':'baffle_part'},
                                    'output':'final','parameters':{'size':{'parameter':'later'}}})
        definition['parameters']['later']={'default':1}
        calls=[]
        def execute(folder,step,parameters,inputs,path):
            calls.append(step['id']);path=path.with_suffix('.json');path.write_text('{}')
            measured={'q06_measurement':{'status':'measured','cap_separation_mm':parameters['thickness_mm']}} if step['id']=='baffle' else {}
            return path,measured
        with tempfile.TemporaryDirectory() as root,patch.object(runtime.cad_execution,'execute',side_effect=execute):
            folder,state=runtime.start(definition,{'thickness_mm':9},root)
            self.assertEqual(state['status'],'check_failed')
            self.assertEqual(calls,['datum','baffle'])
            self.assertEqual(state['check']['id'],'Q06.baffle_thickness')
            basis=copy.deepcopy(state['outputs']['basis'])
            failed_report=state['check_reports']['baffle']['file']
            before=(folder/'state.json').read_bytes()
            with self.assertRaisesRegex(ValueError,'检查失败'):
                runtime.resume(folder,state['revision'],{'later':2})
            self.assertEqual((folder/'state.json').read_bytes(),before)
            self.assertEqual(calls,['datum','baffle'])
            state=runtime.resume(folder,state['revision'],{'thickness_mm':8.4})
            self.assertEqual(state['status'],'completed')
            self.assertEqual(calls,['datum','baffle','baffle','downstream'])
            self.assertEqual(state['outputs']['basis'],basis)
            self.assertTrue((folder/failed_report).exists())
            self.assertEqual(state['ds_status'],'not_evaluated')
        with self.assertRaisesRegex(ValueError,'Missing or invalid measurement'):
            checks.evaluate({'engineering_rules':['Q06.baffle_thickness']},{'q06_measurement':{'status':'not_executed'}})

    def test_q06_execution_and_report_require_the_same_valid_readback(self):
        step = {'id':'solid','output':'baffle','operation':'reference_baffle_solid',
                'engineering_rules':['Q06.baffle_thickness']}
        measured = {'status':'measured','cap_separation_mm':8.4}
        measurements = {'q06_measurement':measured}
        state = {'flow':{'engineering_checks':['Q06'],'steps':[step]}, 'run_id':'test', 'revision':1,
                 'outputs':{'baffle':{'file':'test.CATPart','sha256':'digest','measurements':measurements}}}
        for valid, value in ((False,8.4),(None,9.0),(True,0),(True,-1),(True,False)):
            measured.update(technical_consistency=valid, cap_separation_mm=value)
            with self.assertRaises(ValueError):
                checks.evaluate(step,measurements)
            report = checks.engineering_report(state)
            self.assertEqual(report['not_executed'],1)
            self.assertEqual(report['rule_counts'],{'passed':0,'failed':0,'not_executed':1})
            if not valid:
                self.assertIn('中性面',report['results'][0]['next_action'])
        for value in (8.4,9.0):
            measured.update(technical_consistency=True, cap_separation_mm=value)
            passed = checks.evaluate(step,measurements)[0]['passed']
            report = checks.engineering_report(state)
            self.assertEqual(report['results'][0]['status'],'partial' if passed else 'failed')
        state['outputs'].clear()
        self.assertEqual(checks.engineering_report(state)['not_executed'],1)

    def test_q06_unreliable_construction_is_not_a_design_change(self):
        step={'operation':'reference_baffle_solid','engineering_rules':['Q06.baffle_thickness']}
        measured={'status':'measured','cap_separation_mm':8.4}
        for value in (None,False,1):
            measured['technical_consistency']=value
            with self.assertRaisesRegex(ValueError,'中性面'):
                checks.evaluate(step,{'q06_measurement':measured})
        measured['technical_consistency']=True
        self.assertTrue(checks.evaluate(step,{'q06_measurement':measured})[0]['passed'])

    def test_q03_local_inclination_with_analytic_cone_normals(self):
        import math
        from ai_cad.steering_wheel.reference_baffle import planar_inclination_deg
        # 圆锥沿 X 增径，外法向轴向分量为负。仅验证已知法向的计算。
        for angle in (0, 3, 9, 10, 45):
            slope = math.tan(math.radians(angle))
            for phase in (0, .6, 2.5):
                normal = [-slope, math.cos(phase), math.sin(phase)]
                self.assertAlmostEqual(planar_inclination_deg(normal,[2,0,0]), -angle)
                self.assertAlmostEqual(planar_inclination_deg(normal,[-2,0,0]), angle)
                self.assertAlmostEqual(planar_inclination_deg([-x for x in normal],[1,0,0]), angle)
        for direction in ([0,0,0],[float('nan'),1,0]):
            with self.assertRaises(ValueError):
                planar_inclination_deg([0,1,0],direction)

    def test_q03_planar_observations_are_not_regional_draft_acceptance(self):
        from ai_cad.engineering_report import render_html
        from clients.plugin_panel import report_text
        obs = {'status':'measured','face_count':5,'cap_count':2,'nonplanar_count':1,
               'planar_sides':[{'absolute_angle_deg':0},{'absolute_angle_deg':10}],
               'min_absolute_deg':0,'max_absolute_deg':10}
        state = {'flow':{'engineering_checks':['Q03'],'steps':[
            {'id':'solid','operation':'reference_baffle_solid','output':'part'}]},
            'run_id':'fixture','revision':9,'outputs':{'part':{'sha256':'abc','file':'part.CATPart',
                'measurements':{'draft_angle_deg':10,'q03_planar_observation':obs}}}}
        report = checks.engineering_report(state)
        group = report['results'][0]
        self.assertEqual(group['planar_evidence'][0]['sha256'],'abc')
        self.assertIsNone(group['actual'])
        self.assertEqual(group['status'],'not_implemented')
        self.assertEqual(report['passed']+report['failed'],0)
        self.assertEqual(report['ds_status'],'not_evaluated')
        for text in (report_text([report]),render_html(report,'state.json')):
            self.assertIn('0° 至 10°',text)
            self.assertIn('1 个非平面未测',text)
            self.assertIn('区域拔模仍待判定',text)
        obs.clear()
        obs.update(status='not_executed',reason='未找到侧壁')
        self.assertIn('未找到侧壁',report_text([checks.engineering_report(state)]))
        del state['outputs']['part']
        self.assertEqual(checks.engineering_report(state)['results'][0]['planar_evidence'],[])

    def test_q02_sections_are_evidence_only_and_follow_current_outputs(self):
        from ai_cad.engineering_report import render_html
        from clients.plugin_panel import report_text
        profile = {'area_mm2': 87.48, 'profile_geometry_valid': 1, 'up_to_date': 1}
        ends = {'Rim9_start': {'area_mm2': 87.47, 'up_to_date': True},
                'Rim9_end': {'area_mm2': 87.49, 'up_to_date': True},
                'Rim6_start': {'area_mm2': 151, 'up_to_date': True}}
        state = {'flow': {'engineering_checks': ['Q02'], 'steps': [
            {'id': 'section9_profile', 'operation': 'section_profile', 'output': 'p'},
            {'id': 'ends', 'operation': 'rim_end_sections', 'output': 'e'}]},
            'run_id': 'fixture', 'revision': 8, 'outputs': {
                'p': {'file': 'p.CATPart', 'sha256': 'profile', 'measurements': profile},
                'e': {'file': 'e.CATPart', 'sha256': 'ends', 'measurements': {'end_sections': ends}}}}
        report = checks.engineering_report(state)
        self.assertEqual([o['sha256'] for o in report['observations']], ['profile', 'ends', 'ends'])
        self.assertEqual(report['results'][0]['status'], 'not_implemented')
        self.assertIsNone(report['results'][0]['actual'])
        self.assertEqual(report['failed'], 0)
        self.assertEqual(report['passed'], 0)
        for text in (render_html(report, 'state.json'), report_text([report])):
            self.assertIn('87.48 mm²', text)
            self.assertIn('87.49 mm²', text)
            self.assertIn('仅供轮圈工序复核', text)
            self.assertIn('C07 第 2 项待回复', text)
            self.assertIn('3/9 点区域辐条截面积', text)
        self.assertEqual({o['group'] for o in report['observations']},{'rim_process'})
        state['flow']['engineering_checks']=['Q03']
        self.assertEqual(checks.engineering_report(state)['observations'],report['observations'])
        del state['outputs']['e']
        for invalid in (None, False, -1, 0, float('nan'), float('inf')):
            profile['area_mm2'] = invalid
            self.assertEqual(checks.engineering_report(state)['observations'], [])
        profile.update(area_mm2=145, profile_geometry_valid=0)
        self.assertEqual(checks.engineering_report(state)['observations'], [])

    def test_report_separates_group_rule_and_unjudged_distance(self):
        from ai_cad.engineering_report import render_html, summary_lines
        from clients.plugin_panel import report_text
        state={'flow':{'engineering_checks':['Q04','Q06'],'steps':[
            {'id':'offsets','operation':'section_pair_offsets','output':'o'},
            {'id':'switch_clearance','operation':'clearance','output':'distance'}]},
            'run_id':'fixture','revision':1,'outputs':{
                'o':{'file':'o.CATPart','sha256':'one','measurements':{'q04_measurement':{
                    'status':'measured','signed_offsets_mm':[-6.2]*4+[6.2]}}},
                'distance':{'sha256':'two','measurements':{'minimum_distance_mm':0.0}}}}
        report=checks.engineering_report(state)
        self.assertEqual(report['rule_counts'],{'passed':5,'failed':0,'not_executed':1})
        self.assertEqual(report['partial'],1)
        self.assertEqual(report['not_executed'],1)
        self.assertEqual(report['passed'],0)
        self.assertIsNone(report['pass_rate'])
        self.assertEqual(report['observations'][0]['status'],'pending')
        for renderer in (report_text([report]), render_html(report,'state.json')):
            for line in summary_lines(report):
                self.assertIn(line, renderer)
            self.assertIn('接触和穿透',renderer)
            self.assertNotIn('None mm',renderer)
        measurements=state['outputs']['distance']['measurements']
        measurements.update(first_point_mm=[1,2,3],second_point_mm=[1,2,3])
        report=checks.engineering_report(state)
        stage={'step':{'id':'switch_clearance'},'output':state['outputs']['distance']}
        for text in (report_text([report,stage]),report_text([stage]),render_html(report,'state.json')):
            for label in ('骨架','开关包络'):
                self.assertEqual(text.count(label+'最近点（设计全局 XYZ，mm） (1, 2, 3)'),1)
            self.assertIn('接触和穿透',text)
        measurements['second_point_mm']=[1,2,6]
        bad=checks.engineering_report(state)['observations'][0]
        self.assertNotIn('first_point_mm',bad)
        self.assertIn('需复核',bad['reason'])
        measurements['minimum_distance_mm']=3
        self.assertNotIn('零距离',report_text([stage]))
        del state['outputs']['distance']
        self.assertEqual(checks.engineering_report(state)['observations'],[])

    def test_engineering_gaps_cannot_be_promoted_by_technical_success(self):
        state={'flow':{'engineering_checks':['Q01','Q02','Q03','Q04','Q05','Q06','Q07','Q08']},
               'run_id':'fixture','revision':4,'status':'completed','ds_status':'passed',
               'outputs':{'solid':{'measurements':{'volume_mm3':1000,'draft_angle_deg':10}}}}
        report=checks.engineering_report(state)
        self.assertEqual(report['total'],8)
        self.assertEqual(report['not_implemented'],6)
        self.assertEqual(report['partial'],0)
        self.assertEqual(report['not_executed'],2)
        self.assertEqual(report['passed'],0)
        self.assertIsNone(report['pass_rate'])
        self.assertEqual(report['ds_status'],'not_evaluated')
        for result in report['results']:
            self.assertTrue(result['reason']);self.assertTrue(result['next_action'])
            self.assertTrue(result['source_cells']);self.assertIsNone(result['actual'])

    def test_engineering_report_is_persisted_for_current_revision(self):
        with tempfile.TemporaryDirectory() as name:
            state={'flow':{'engineering_checks':['Q06']},'run_id':'fixture','revision':2}
            runtime.publish(Path(name),state)
            saved=runtime.read(Path(name)/'state.json')
            self.assertEqual(saved['engineering_report']['revision'],saved['revision'])
            self.assertEqual(saved['ds_status'],'not_evaluated')
        for identities in (['Q01','Q01'],['not-a-rule']):
            with self.assertRaises(ValueError):
                checks.engineering_report({'flow':{'engineering_checks':identities},'run_id':'f','revision':0})

    def setUp(self):
        self.step={'id':'part','output':'part_asset','checks':[
            {'id':'volume','measurement':'volume_mm3','minimum':900,'maximum':1100,
             'unit':'mm3','source':'fixture only','version':'1'},
            {'id':'height','measurement':'thickness_mm','maximum':10,
             'unit':'mm','source':'fixture only','version':'1'}]}

    def test_all_results_including_upper_bound_failure(self):
        results=checks.evaluate(self.step,{'volume_mm3':1000,'thickness_mm':12})
        self.assertEqual([r['passed'] for r in results],[True,False])
        self.assertEqual(results[1]['actual'],12)
        self.assertTrue(all(r['passed'] for r in checks.evaluate(self.step,{'volume_mm3':900,'thickness_mm':10})))

    def test_invalid_measurements_are_technical_errors(self):
        for value in (None,True,'10',float('nan'),float('inf')):
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'measurement'):
                checks.evaluate(self.step,{'volume_mm3':1000,'thickness_mm':value})

    def test_invalid_rules_rejected(self):
        variants=[]
        for field,value in [('minimum',1200),('maximum',float('inf')),('source',''),('version',''),('unit','')]:
            step=copy.deepcopy(self.step);step['checks'][0][field]=value;variants.append(step)
        step=copy.deepcopy(self.step);step['checks'][1]['id']='volume';variants.append(step)
        variants.extend([{'checks':[]},{'check':{},'checks':self.step['checks']}])
        for step in variants:
            with self.subTest(step=step),self.assertRaises(ValueError):checks.rules_for(step)

    def test_legacy_rule_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'Legacy check'):
            checks.evaluate({'check':{'measurement':'v','minimum':2,'source':'legacy fixture'}},{'v':1})

    def test_reports_preserve_failed_attempt_and_bind_output(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            state={'run_id':'fixture','revision':0,'status':'running','outputs':{'part_asset':{'file':'part.CATPart','sha256':'old'}},
                   'attempts':[{}],'events':[],'ds_status':'not_evaluated'}
            self.assertFalse(runtime.check_step(folder,state,self.step,{'volume_mm3':1000,'thickness_mm':12}))
            failed=state['check_reports']['part'].copy()
            original=(folder/failed['file']).read_bytes()
            state['outputs']['part_asset']['sha256']='new'
            self.assertTrue(runtime.check_step(folder,state,self.step,{'volume_mm3':1000,'thickness_mm':10}))
            passed=state['check_reports']['part']
            self.assertNotEqual(failed['file'],passed['file'])
            self.assertEqual((folder/failed['file']).read_bytes(),original)
            self.assertEqual(runtime.digest(folder/passed['file']),passed['sha256'])
            self.assertEqual(len(state['events']),2)
            self.assertEqual(runtime.read(folder/passed['file'])['ds_status'],'not_evaluated')


if __name__=='__main__':unittest.main()
