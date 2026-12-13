import copy
import hashlib
import tempfile
import unittest
from pathlib import Path
from ai_cad.input_bindings import snapshot, verify


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.sources = {}
        for key in ('appearance', 'column'):
            path = Path(self.temp.name)/(key+'.CATPart'); path.write_bytes(('customer '+key).encode())
            self.sources[key] = {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                                 'unit': 'mm', 'coordinate_system': 'design_global'}
        self.roles = {'A面': 'surface', '管柱轴线': 'curve'}
        self.bindings = {role: {'source': source, 'object_path': [{'collection': 'HybridShapes', 'name': role}]}
                         for role, source in zip(self.roles, self.sources)}

    def test_customer_multifile_snapshot_is_independent_of_registered_sample(self):
        frozen = snapshot(self.sources, self.bindings, self.roles)
        verify(frozen)
        self.bindings['A面']['object_path'][0]['name'] = 'changed'
        self.assertEqual(frozen['bindings']['A面']['object_path'][0]['name'], 'A面')
        self.assertEqual(frozen['required_roles'], self.roles)

    def test_review_is_frozen_and_reported_without_paths_across_revisions(self):
        from ai_cad.steering_wheel.checks import engineering_report
        from ai_cad.engineering_report import render_html
        from clients.plugin_panel import report_text
        guides = {name:[{'length_mm':1,'samples_mm':[i,0,1-2*i,i,0,.5-2*i,i,0,-2*i]}]
                  for i,name in enumerate(('twelve','nine','six'))}
        review = {k:{'method':'manual','pool':10,'choices':[]} for k in guides}
        review['twelve'].update(method='edited',choices=[[2,3]])
        review['nine']['method']='accepted'
        frozen = snapshot(self.sources,self.bindings,self.roles,guides,selection_review=review)
        review['twelve']['choices'][0][0]=0
        verify(frozen)
        state = {'run_id':'test','revision':1,'flow':{'input_snapshot':frozen,'engineering_checks':['Q02']}}
        first = engineering_report(state)
        state['revision'] = 9
        self.assertEqual(first['selection_sha256'],engineering_report(state)['selection_sha256'])
        for rendered in (render_html(first,'report.json'), report_text([first])):
            for value in ['建议后调整','手动选择','采纳建议','2/3',first['selection_sha256']]:
                self.assertIn(value,rendered)
            self.assertNotIn(self.sources['appearance']['path'],rendered)
        first['selection_review']['nine']['method']='manual'
        self.assertEqual(frozen['selection_review']['nine']['method'],'accepted')
        frozen['guide_selections']['six'][0]['samples_mm'][0]+=1
        self.assertNotEqual(first['selection_sha256'],engineering_report(state)['selection_sha256'])
        for invalid in (review,{},dict(review,unknown={}),dict(review,twelve={'method':'manual','choices':[],'pool':True})):
            with self.assertRaisesRegex(ValueError,'选区'):
                snapshot(self.sources,self.bindings,self.roles,guides,selection_review=invalid)

    def test_shared_source_can_supply_multiple_roles(self):
        del self.sources['column']; self.bindings['管柱轴线']['source'] = 'appearance'
        self.assertEqual(len(snapshot(self.sources, self.bindings, self.roles)['sources']), 1)

    def test_changed_file_cannot_refresh_frozen_version(self):
        frozen = snapshot(self.sources, self.bindings, self.roles)
        old = copy.deepcopy(frozen)
        Path(self.sources['appearance']['path']).write_bytes(b'changed geometry')
        with self.assertRaisesRegex(ValueError, 'version changed'): verify(frozen)
        self.assertEqual(frozen, old)

    def test_missing_unknown_or_malformed_role_rejected(self):
        for bad in ({}, {**self.bindings, 'extra': self.bindings['A面']},
                    {**self.bindings, 'A面': {'source': 'unknown', 'object_path': []}},
                    {**self.bindings, 'A面': {'source': 'appearance', 'object_path': [{'collection': '__dict__', 'name': 'A'}]}}):
            with self.subTest(binding=bad), self.assertRaises(ValueError): snapshot(self.sources, bad, self.roles)

    def test_duplicate_source_paths_relative_path_and_local_coordinates_rejected(self):
        for field, value in [('path', self.sources['appearance']['path']), ('path', 'relative.CATPart'),
                             ('coordinate_system', 'part_local'), ('unit', 'm'), ('sha256', 'new')]:
            sources = copy.deepcopy(self.sources); sources['column'][field] = value
            with self.subTest(field=field,value=value), self.assertRaises(ValueError): snapshot(sources, self.bindings, self.roles)

    def test_direct_run_preflights_separate_switch_and_shared_column_before_first_step(self):
        from unittest.mock import Mock,patch
        from ai_cad.input_bindings import compile_workflow
        from ai_cad.steering_wheel import runtime, inputs, design_inputs, native_symmetry
        workflow=Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json'
        definition=runtime.read(workflow)
        points={'左侧特征点1':[0,-5,10], '左侧特征点3':[0,5,10],
                '左侧特征点2':[0,-6,-10], '左侧特征点4':[0,6,-10],
                '管柱轴线':[-10,0,0, 0,0,0, 10,0,0]}
        bindings={role:{'source':'column' if role in ('管柱轴线','开关包络') else 'appearance',
                        'object_path':[{'collection':'HybridShapes','name':role}]}
                  for role in definition['input_roles']}
        compiled,_=compile_workflow(definition,self.sources,bindings)
        self.assertEqual(compiled['input_roles']['开关包络'],
                         dict(asset='customer_input_1',binding='开关包络',family='surface'))
        for bad in ('开关包络','对称基准',None):
            with self.subTest(bad=bad):
                def measure(doc,role):
                    family='point' if role==bad else definition['input_roles'][role]['family']
                    return dict(family=family,positions_mm=points.get(role,[0,0,0]))
                app=Mock()
                docs=[Mock(),Mock()]
                app.Documents.NewFrom.side_effect=docs
                axis=[0,1,0] if bad=='对称基准' else [1,0,0]
                with patch.object(inputs.cad_session,'connect',return_value=app), patch.object(
                        inputs,'resolve_object',side_effect=lambda part,path:path[-1]['name']), patch.object(
                        design_inputs,'_measure',side_effect=measure), patch.object(
                        native_symmetry,'column_direction',return_value=axis), patch.object(
                        runtime,'drive',side_effect=lambda folder,state:state) as drive:
                    folder,state=runtime.start(compiled,{},self.temp.name)
                for doc in docs:
                    doc.Close.assert_called_once()
                if bad:
                    drive.assert_not_called()
                    self.assertEqual(state['status'],'needs_input')
                    self.assertEqual(state['input_issues'][0]['binding'],bad)
                    self.assertEqual(state['outputs'],{})
                else:
                    drive.assert_called_once()
                    measured=runtime.read(folder/'state.json')['outputs']['customer_input_1']['measurements']
                    self.assertEqual(measured['开关包络']['family'],'surface')
                    self.assertEqual(measured['管柱轴线']['direction'],axis)

    def test_unused_source_rejected(self):
        self.sources['unused'] = self.sources['appearance']
        with self.assertRaisesRegex(ValueError, 'explicit role'): snapshot(self.sources, self.bindings, self.roles)

    def test_compilation_rewires_import_and_later_envelope_without_mutating_template(self):
        import json
        from ai_cad.input_bindings import compile_workflow
        definition=json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        original=copy.deepcopy(definition)
        bindings={role:{'source':'column' if role in ('管柱轴线','开关包络') else 'appearance',
                        'object_path':[{'collection':'HybridShapes','name':'customer-'+role}]}
                  for role in definition['input_roles']}
        compiled,primary=compile_workflow(definition,self.sources,bindings)
        self.assertEqual(definition,original)
        self.assertEqual(set(compiled['external_objects']),{'customer_input_0','customer_input_1'})
        self.assertEqual(primary,'customer_input_0')
        first=compiled['steps'][0]
        self.assertEqual(len(first['inputs']),2)
        envelope=next(step for step in compiled['steps'] if step['id']=='switch_clearance')
        self.assertEqual(envelope['inputs']['second'],'customer_input_1')
        self.assertEqual(envelope['parameters']['second_binding'],'开关包络')
        from copy import deepcopy
        expected=deepcopy(original['steps'][1:])
        for item in expected:
            if item['id'] in ('spoke_locators','switch_clearance'):
                port='switch' if item['id']=='spoke_locators' else 'second'
                item['inputs'][port]='customer_input_1'
                item['parameters'][port+'_binding']='开关包络'
        self.assertEqual(compiled['steps'][1:],expected)
        verify(compiled['input_snapshot'])

    def test_current_input_guide_selection_changes_only_edges_and_is_frozen(self):
        import json
        from ai_cad.input_bindings import compile_workflow
        definition = json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        bindings = {role: {'source': 'column' if role == '管柱轴线' else 'appearance',
                          'object_path': [{'collection': 'HybridShapes', 'name': role}]}
                    for role in definition['input_roles']}
        ordinary, _ = compile_workflow(definition, self.sources, bindings)
        selected = {name: [{'length_mm': 10.0 + i, 'samples_mm': [i, 0, 10-20*i, i, 0, 5-20*i, i, 0, -20*i]}]
                    for i, name in enumerate(('twelve', 'nine', 'six'))}
        section_choices = copy.deepcopy(next(s for s in definition['steps'] if s['operation']=='section_sources')['parameters']['curves'])
        for edge in section_choices.values():
            edge['length_mm'] *= 1.01
            edge['samples_mm'] = [v*1.01 for v in edge['samples_mm']]
        spoke_choices = {name: {'edges': [
            {'length_mm': 10+i, 'samples_mm': [i,0,0,i,5,0,i,10,0]} for i in (1,2)],
            'anchor_endpoints': [{'edge':0,'endpoint':1}, {'edge':1,'endpoint':0}]}
            for name in ('middle', 'baffle')}
        compiled, _ = compile_workflow(definition, self.sources, bindings, selected, section_choices, spoke_choices)
        expected = copy.deepcopy(ordinary)
        expected['input_snapshot']['guide_selections'] = copy.deepcopy(selected)
        expected['input_snapshot']['section_selections'] = copy.deepcopy(section_choices)
        expected['input_snapshot']['spoke_selections'] = copy.deepcopy(spoke_choices)
        locators = next(s for s in expected['steps'] if s['operation']=='reference_spoke_locators')['parameters']
        for group, key in [('middle','boundary'),('baffle','boundary_sources')]:
            locators[group][key]['source_edge_bindings'] = copy.deepcopy(spoke_choices[group]['edges'])
            locators[group][key]['anchor_endpoints'] = copy.deepcopy(spoke_choices[group]['anchor_endpoints'])
        next(s for s in expected['steps'] if s['operation']=='section_sources')['parameters']['curves'] = copy.deepcopy(section_choices)
        guides = next(s for s in expected['steps'] if s['operation'] == 'rim_guides')['parameters']['guides']
        for name, edges in selected.items(): guides[name]['edges'] = copy.deepcopy(edges)
        self.assertEqual(compiled, expected)
        verify(compiled['input_snapshot'])
        spoke_choices['middle']['edges'][0]['length_mm'] = 99
        self.assertNotEqual(compiled['input_snapshot']['spoke_selections']['middle']['edges'][0]['length_mm'], 99)
        missing = copy.deepcopy(definition)
        missing['steps'] = [s for s in missing['steps'] if s['operation']!='reference_spoke_locators']
        with self.assertRaisesRegex(ValueError, 'exactly one spoke'):
            compile_workflow(missing, self.sources, bindings, spoke_selections=spoke_choices)
        selected['twelve'][0]['length_mm'] = 99
        self.assertEqual(compiled['input_snapshot']['guide_selections']['twelve'][0]['length_mm'], 10)
        verify(compiled['input_snapshot'])
        sections_only, _ = compile_workflow(definition, self.sources, bindings, section_selections=section_choices)
        verify(sections_only['input_snapshot'])
        section_choices['Section12Source1']['length_mm'] = 99
        self.assertNotEqual(compiled['input_snapshot']['section_selections']['Section12Source1']['length_mm'], 99)
        no_section = copy.deepcopy(definition)
        no_section['steps'] = [s for s in no_section['steps'] if s['operation'] != 'section_sources']
        with self.assertRaisesRegex(ValueError, 'exactly one section'):
            compile_workflow(no_section, self.sources, bindings, section_selections=section_choices)
        definition['steps'] = [s for s in definition['steps'] if s['operation'] != 'rim_guides']
        with self.assertRaisesRegex(ValueError, 'does not declare'):
            compile_workflow(definition, self.sources, bindings, selected)

    def test_continuous_half_rim_freezes_one_chain_for_all_stations(self):
        from ai_cad.input_bindings import compile_workflow
        from ai_cad.guide_chain import shared_contour
        from ai_cad.steering_wheel import design_parameters as dp, rim_guides, flow
        import json
        path = Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json'
        definition = json.loads(path.read_text(encoding='utf8'))
        bindings = {role: {'source': 'column' if role == '管柱轴线' else 'appearance',
                          'object_path': [{'collection':'HybridShapes','name':role}]}
                    for role in definition['input_roles']}
        edge = dict(length_mm=314.159, samples_mm=[0,0,-100,0,-100,0,0,0,100])
        shape = {'continuous':[edge]}
        review = dict(continuous=dict(method='manual',pool=4,choices=[]))
        compiled,_ = compile_workflow(definition,self.sources,bindings,shape,selection_review=review)
        verify(compiled['input_snapshot'])
        dp.configure_design(definition,compiled,{})
        step = next(s for s in compiled['steps'] if s['operation']=='rim_guides')
        guides = step['parameters']['guides']
        self.assertTrue(shared_contour(guides))
        self.assertEqual(rim_guides.trim_topology(guides),314.159)
        self.assertEqual(dp.search_offset(dict(point_mm=[0,0,0],normal=[0,1,0]),[edge],True)['value_mm'],414.159)
        basis=dict(sha256='a'*64,measurements=dict(y=[0,1,0],x=[0,0,-1],origin_mm=[0,0,0]))
        state=dict(flow=compiled,outputs={step['inputs']['source']:basis},
                   parameters={'guide_extension_mm':5},parameter_sources={'guide_extension_mm':'default'})
        values,decision=dp.prepare(step,flow.resolve(step['parameters'],state['parameters']),state,{'source':basis})
        self.assertTrue(values['station_plan']['shared'])
        self.assertEqual(decision['trim_plan']['six']['start_index'],1)
        self.assertEqual(decision['trim_plan']['twelve']['start_index'],0)
        self.assertEqual(rim_guides.bind_surface_selections({'guides':guides},[edge]),
                         dict(twelve=[0],nine=[0],six=[0]))
        edge['length_mm']=1
        self.assertEqual(guides['nine']['edges'][0]['length_mm'],314.159)
        with self.assertRaises(ValueError):
            snapshot(self.sources,self.bindings,self.roles,dict(shape,nine=[edge]))
        with self.assertRaises(ValueError):
            dp.search_offset(dict(point_mm=[0,0,0],normal=[0,1,0]),
                             [dict(length_mm=314.159,samples_mm=[0,1,-100,0,-100,0,0,0,100])],True)

    def test_clock_regions_check_the_whole_chain_including_split_edges(self):
        def edge(a, b):
            return {'length_mm':abs(b-a),'samples_mm':[0,0,a,0,0,(a+b)/2,0,0,b]}
        top = [edge(3,4), edge(5,4)]
        groups = {'twelve':top, 'nine':[edge(1,2)], 'six':[edge(-1,0)]}
        frozen = snapshot(self.sources,self.bindings,self.roles,groups)
        self.assertEqual(frozen['guide_selections']['twelve'],top[::-1])
        for changed in (dict(groups,nine=top),dict(groups,nine=[edge(1,3.5)]),
                        dict(groups,twelve=groups['six'],six=top),
                        dict(groups,nine=[{'length_mm':1,'samples_mm':[0,0,1,0,.5,1,0,1,1]}])):
            with self.assertRaisesRegex(ValueError,'引导选区'):
                snapshot(self.sources,self.bindings,self.roles,changed)

    def test_invalid_and_reversed_duplicate_guide_selections_rejected(self):
        edge = {'length_mm': 10, 'samples_mm': [0, 0, 0, 0, 5, 0, 0, 10, 0]}
        selections = {name: [copy.deepcopy(edge)] for name in ('twelve', 'nine', 'six')}
        for bad in ({}, {**selections, 'nine': []},
                    {**selections, 'nine': [{**edge, 'length_mm': float('nan')}]},
                    {**selections, 'nine': [edge, {**edge, 'samples_mm': [0, 10, 0, 0, 5, 0, 0, 0, 0]}]}):
            with self.subTest(selection=bad), self.assertRaises(ValueError):
                snapshot(self.sources, self.bindings, self.roles, bad)

    def test_snapshot_rejects_near_duplicate_before_chain_ordering(self):
        a = {'length_mm':10, 'samples_mm':[0,0,0,0,0,5,0,0,10]}
        b = {'length_mm':10.000001, 'samples_mm':[0,0,10,0,0,5.000001,0,0,0]}
        with self.assertRaisesRegex(ValueError,'Duplicate guide'):
            snapshot(self.sources,self.bindings,self.roles,{'nine':[a,b],'six':[a],'twelve':[a]})

    def test_invalid_spoke_edges_and_endpoint_roles_rejected(self):
        choice = {'edges': [{'length_mm': 10, 'samples_mm': [i,0,0,i,5,0,i,10,0]} for i in (1,2)],
                  'anchor_endpoints': [{'edge':0,'endpoint':0},{'edge':1,'endpoint':1}]}
        for field,value in [('edges', []), ('edges', [choice['edges'][0]]*2),
                            ('anchor_endpoints',[{'edge':0,'endpoint':2},{'edge':1,'endpoint':1}]),
                            ('anchor_endpoints',[{'edge':True,'endpoint':0},{'edge':1,'endpoint':1}]),
                            ('anchor_endpoints',[{'edge':0,'endpoint':0},{'edge':0,'endpoint':1}]),
                            ('anchor_endpoints',[{'edge':0,'endpoint':0}]*2)]:
            bad = copy.deepcopy(choice);bad[field]=value
            with self.subTest(field=field,value=value), self.assertRaises(ValueError):
                snapshot(self.sources,self.bindings,self.roles,spoke_selections={'middle':bad,'baffle':choice})

        joined = copy.deepcopy(choice)
        joined['edges'][1]['samples_mm'][6:] = [1,0,0]
        with self.assertRaisesRegex(ValueError,'端点重合'):
            snapshot(self.sources,self.bindings,self.roles,spoke_selections={'middle':choice,'baffle':joined})

    def test_application_persists_customer_definition_and_uses_a_surface_directory(self):
        import json,uuid
        from unittest.mock import patch
        from ai_cad.application import Application
        definition=json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        bindings={role:{'source':'column' if role=='管柱轴线' else 'appearance','object_path':[{'collection':'HybridShapes','name':role}]}
                  for role in definition['input_roles']}
        root=Path(self.temp.name)/'service'
        app=Application(root,{'design':definition},connector_factory=lambda b:lambda:None)
        self.addCleanup(app.close)
        request={'request_id':uuid.uuid4().hex,'command':'start','workflow':'design','binding':{'pid':123},'parameters':{},
                 'design_inputs':{'sources':self.sources,'bindings':bindings}}
        spokes = {name: {'edges': [
            {'length_mm':10+i,'samples_mm':[i,0,0,i,5,0,i,10,0]} for i in (1,2)],
            'anchor_endpoints':[{'edge':0,'endpoint':0},{'edge':1,'endpoint':1}]}
            for name in ('middle','baffle')}
        request['design_inputs']['spoke_selections'] = copy.deepcopy(spokes)
        request['design_inputs']['guide_selections'] = {
            name: [{'length_mm':10+i,'samples_mm':[i,0,10-20*i,i,0,5-20*i,i,0,-20*i]}]
            for i,name in enumerate(('twelve','nine','six'))}
        request['design_inputs']['section_selections'] = copy.deepcopy(next(
            s for s in definition['steps'] if s['operation']=='section_sources')['parameters']['curves'])
        with patch.object(app.pool,'submit') as worker:
            result=app.submit(request)
        worker.assert_called_once()
        task=json.loads((root/result['task_id']/'task.json').read_text(encoding='utf-8'))
        self.assertIn('input_snapshot',task['definition'])
        self.assertEqual(task['definition']['input_snapshot']['spoke_selections'], spokes)
        self.assertEqual(Path(task['runtime_root']).parent,Path(self.temp.name)/'AI_CAD_Output')
        self.assertEqual(task['definition']['external_objects']['customer_input_0']['sha256'],self.sources['appearance']['sha256'])
        # 本测试不执行CAD；错误契约必须在新任务被接纳前拒绝。
        request['request_id']=uuid.uuid4().hex;request['input_paths']={}
        with self.assertRaisesRegex(ValueError,'cannot mix'):app.submit(request)



if __name__ == '__main__': unittest.main()
