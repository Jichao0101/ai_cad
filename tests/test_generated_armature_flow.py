"""新骨架流程的输入闭环和局部失效契约；不以此代替CAD验收。"""
import json
import unittest
import hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from ai_cad.steering_wheel import flow


class GeneratedArmatureFlowTests(unittest.TestCase):
    def test_recovery_requires_preserved_bridge_files_and_associated_closures(self):
        from tempfile import TemporaryDirectory
        from tests.cad.verify_variant_flow import verify_bridge_evidence
        with TemporaryDirectory() as tmp:
            root = Path(tmp)/'run'
            root.mkdir()
            names = ['Rim12_end','Rim9_start','Rim9_end','Rim6_start']
            ends = {n:dict(face_reference=n,up_to_date=True,area_mm2=80,perimeter_mm=57,
                           closure_error_mm=0,guide_endpoint_mm=[0,0,i],plane_normal=[0,0,1],
                           face_center_mm=[0,1,i]) for i,n in enumerate(names)}
            points = {n:dict(source_reference=n,loft_closing_reference=n+'_ClosingPoint',
                             coordinates_mm=[i,2,3],offset_mm=[0,0,0]) for i,n in enumerate(names)}
            outputs = {}
            for key, values in [
                ('rim_end_sections_part',dict(reopened_verified=True,end_count=4,end_sections=ends)),
                ('rim_bridges_part',dict(bridges={'Bridge12To9':{},'Bridge9To6':{}},closing_points=points))]:
                path = root/(key+'.CATPart')
                path.write_bytes(key.encode())
                outputs[key] = dict(file=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                    measurements=values)
            snapshot = dict(runtime_root=tmp,state=dict(run_id='run',outputs=outputs))
            first = json.loads(json.dumps(verify_bridge_evidence(snapshot)))
            self.assertEqual(first,verify_bridge_evidence(snapshot,first))
            for row, key, value in [(points[names[0]],'offset_mm',[1,0,0]),
                                    (points[names[1]],'loft_closing_reference',names[2]+'_ClosingPoint'),
                                    (ends[names[3]],'area_mm2',81),
                                    (outputs['rim_end_sections_part']['measurements'],'reopened_verified',False)]:
                old = row[key]
                row[key] = value
                with self.assertRaises(ValueError):
                    verify_bridge_evidence(snapshot,first)
                row[key] = old
            path.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                verify_bridge_evidence(snapshot,first)

    def test_guide_step_checks_both_later_boundaries_before_creating_container(self):
        import copy
        from ai_cad.steering_wheel import rim_guides,inputs
        plan = flow.expand_spoke_layouts(self.definition)
        self.assertNotIn('boundary_checks',self.steps[4]['parameters'])
        values = {k:v['default'] for k,v in plan['parameters'].items()}
        parameters = flow.resolve(plan['steps'][4]['parameters'],values)
        candidates = [e for spec in parameters['guides'].values() for e in spec['edges']]
        for group in ('middle','baffle'):
            candidates.extend(parameters['boundary_checks'][group])
        matched = rim_guides.bind_surface_selections(parameters, candidates[::-1])
        self.assertEqual(sum(map(len,matched.values())),9)
        swapped = copy.deepcopy(parameters)
        guides = swapped['guides']
        guides['twelve'], guides['six'] = guides['six'], guides['twelve']
        with self.assertRaisesRegex(inputs.InputSelectionError, '上下颠倒'):
            rim_guides.bind_surface_selections(swapped, candidates)
        doc = Mock()
        doc.Part.HybridBodies.Count = 0
        doc.GetWorkbench.return_value.GetMeasurable.side_effect = lambda ref:ref
        for pool,detail in [(candidates[:-1],'没有匹配'),(candidates+[candidates[-1]],'2 条匹配')]:
            references=[SimpleNamespace(Length=e['length_mm'],samples=e['samples_mm']) for e in pool]
            with patch.object(rim_guides,'resolve_object'),patch.object(
                    rim_guides,'_topology',return_value=references) as scan,patch.object(
                    rim_guides,'_values',side_effect=lambda ref,*_:ref.samples):
                with self.assertRaisesRegex(inputs.InputSelectionError,'辐板段切除第 2 条边.*'+detail):
                    rim_guides.create(doc,parameters)
                scan.assert_called_once()
            doc.Part.HybridBodies.Add.assert_not_called()
        other = copy.deepcopy(self.definition)
        other['steps'][19]['parameters']['middle']['boundary']['surface_path'] = []
        with self.assertRaisesRegex(ValueError,'同一张 A 面'):
            flow.expand_spoke_layouts(other)

    def test_missing_or_reversed_intersection_requires_selection_before_extract(self):
        import copy
        from ai_cad.steering_wheel import section_sources,inputs
        params=self.steps[7]['parameters']
        curves=params['curves']
        for mode in ('missing','ambiguous','reversed'):
            doc=Mock()
            pool=copy.deepcopy(list(curves.values()))
            if mode=='missing':
                pool.pop()
            elif mode=='ambiguous':
                pool.append(pool[-1])
            else:
                points=pool[-1]['samples_mm']
                pool[-1]['samples_mm']=points[6:]+points[3:6]+points[:3]
            with patch.object(section_sources,'intersect',return_value=pool):
                with self.assertRaisesRegex(inputs.InputSelectionError,list(curves)[-1]):
                    section_sources.create(doc,params)
            doc.Part.HybridShapeFactory.AddNewExtract.assert_not_called()

    def test_lifecycle_inventory_tracks_all_registered_steps_and_gates(self):
        root = Path(__file__).resolve().parents[1]
        audit = json.loads((root/'migration/execution-contract-audit.json').read_text(encoding='utf8'))
        import hashlib
        source = audit['basic_steps_source']
        self.assertEqual(hashlib.sha256((root/source['path']).read_bytes()).hexdigest(),source['sha256'])
        self.assertEqual([s['id'] for s in self.steps], [r['id'] for r in audit['basic_steps']])
        for step, record in zip(self.steps, audit['basic_steps'], strict=True):
            with self.subTest(step=step['id']):
                for key in ('operation','inputs','output'):
                    self.assertEqual(step[key],record[key])
                self.assertEqual([c['measurement'] for c in step.get('checks',[])],record['checks'])
                self.assertEqual(step.get('engineering_rules',[]),record['engineering_rules'])
                self.assertEqual(step.get('requires_confirmation',False),record['confirmation'])

    def test_locator_input_preflight_checks_both_boundaries_without_mutation(self):
        from ai_cad.steering_wheel import reference_spoke
        doc = Mock()
        doc.Part.IsUpToDate.return_value = True
        source = Mock()
        names = list(self.steps[19]['parameters']['rim']['profile_lines'].values())
        elements = [Mock(Name=name, Construction=False, ReportName=i) for i,name in enumerate(names,1)]
        for element in elements:
            element._oleobj_.GetTypeInfo.return_value.GetDocumentation.return_value = ('Line2D',)
        source.GeometricElements.Count = len(elements)
        source.GeometricElements.Item.side_effect = lambda i: elements[i-1]
        with patch.object(reference_spoke,'resolve_object',return_value=source), \
             patch.object(reference_spoke,'_bind_surface_edges') as bind:
            reference_spoke.validate_locator_inputs(doc,self.steps[19]['parameters'])
            self.assertEqual(bind.call_count,2)
        doc.Part.Bodies.Add.assert_not_called()
        doc.Part.Inactivate.assert_not_called()

    def test_locator_late_input_failure_precedes_width_change_and_closes_copy(self):
        import tempfile
        from ai_cad.steering_wheel import reference_spoke, cad_execution
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder/'input.CATPart').write_bytes(b'test source')
            target = folder/'target.CATPart'
            doc = Mock(FullName=str(target))
            doc.Part.IsUpToDate.return_value = True
            app = Mock()
            app.Documents.Open.return_value = doc
            with patch.object(cad_execution.cad_session,'connect',return_value=app), \
                 patch.object(reference_spoke,'resolve_object'), \
                 patch.object(reference_spoke,'_bind_surface_edges',side_effect=[[],ValueError('second boundary ambiguous')]), \
                 patch.object(reference_spoke,'update_baffle_width') as change:
                with self.assertRaisesRegex(ValueError,'second boundary ambiguous'):
                    cad_execution.execute(folder,self.steps[19],self.steps[19]['parameters'],
                                          {'source':{'file':'input.CATPart', 'sha256': hashlib.sha256((folder/'input.CATPart').read_bytes()).hexdigest()}},target)
                change.assert_not_called()
            doc.Part.Bodies.Add.assert_not_called()
            doc.Close.assert_called_once()
            doc.Save.assert_not_called()

    def test_locator_group_preflight_rejects_last_operation_config_before_connecting(self):
        import copy
        from ai_cad.steering_wheel import reference_spoke, cad_execution
        valid = copy.deepcopy(self.steps[19]['parameters'])
        reference_spoke.validate_locator_parameters(valid)
        cases = []
        missing = copy.deepcopy(valid)
        del missing['rim']['boundary']['depth_mm']
        cases.append(missing)
        invalid = copy.deepcopy(valid)
        invalid['rim']['draft']['angle_deg'] = float('nan')
        cases.append(invalid)
        reference = copy.deepcopy(valid)
        reference['rim']['boundary']['constraints'][-1]['refs'] = ['missing_curve']
        cases.append(reference)
        endpoints = copy.deepcopy(valid)
        endpoints['baffle']['boundary_sources']['anchor_endpoints'][1] = {'edge':2,'endpoint':0}
        cases.append(endpoints)
        for parameters in cases:
            with self.subTest(parameters=parameters['rim']['draft']), \
                 patch.object(cad_execution.cad_session,'connect') as connect, \
                 patch.object(cad_execution.shutil,'copyfile') as copyfile:
                with self.assertRaises(ValueError):
                    cad_execution.execute(Path.cwd(), self.steps[19], parameters, {}, Path.cwd()/'unused')
                connect.assert_not_called()
                copyfile.assert_not_called()

    def test_spoke_assembly_preflight_and_preserved_operation_order(self):
        from ai_cad.steering_wheel import reference_spoke
        names = ['辐条轮圈段','辐条中间段','辐条辐板段',
                 '辐条轮圈段与中间段之间的桥接封闭段','辐条辐板段与中间段之间的桥接封闭段']
        for failure in (None, 'last_body', 'insertion', 'outdated', 'replay'):
            with self.subTest(failure=failure):
                doc = Mock()
                part = doc.Part
                bodies = {name:Mock(Name=name) for name in names}
                part.Bodies.Count = 1 if failure=='replay' else 0
                def body_at(key):
                    if isinstance(key,int):
                        return SimpleNamespace(Name='辐条')
                    if failure=='last_body' and key==names[-1]:
                        raise RuntimeError('missing last body')
                    return bodies[key]
                part.Bodies.Item.side_effect = body_at
                mirror, insertion = Mock(), Mock()
                def shape_at(key):
                    if key=='Assemble.辐板':
                        if failure=='insertion':
                            raise RuntimeError('missing insertion')
                        return insertion
                    return mirror
                part.MainBody.Shapes.Item.side_effect = shape_at
                part.IsUpToDate.return_value = failure!='outdated'
                if failure is not None:
                    with self.assertRaises((ValueError,RuntimeError)):
                        reference_spoke.assemble_spokes(doc)
                    part.Inactivate.assert_not_called()
                    part.Bodies.Add.assert_not_called()
                    part.ShapeFactory.AddNewAssemble.assert_not_called()
                else:
                    result = reference_spoke.assemble_spokes(doc)
                    self.assertEqual([c.args[0] for c in part.ShapeFactory.AddNewAssemble.call_args_list],
                                     [*bodies.values(),result])
                    part.Inactivate.assert_called_once_with(mirror)
                    part.Activate.assert_called_once_with(mirror)
                    self.assertIs(part.InWorkObject,mirror)

    def test_baffle_width_preflight_preserves_geometry_when_late_reference_is_missing(self):
        from ai_cad.steering_wheel import reference_spoke
        for failure in ('mirror', 'neutral_measurement'):
            with self.subTest(failure=failure):
                doc = Mock()
                width = SimpleNamespace(Name='辐板宽度', Dimension=SimpleNamespace(Value=65.0))
                sketch = doc.Part.HybridBodies.Item.return_value.HybridBodies.Item.return_value.HybridSketches.Item.return_value
                sketch.Constraints.Count = 1
                sketch.Constraints.Item.return_value = width
                body = Mock()
                body._oleobj_.GetTypeInfo.return_value.GetDocumentation.return_value = ('Body',)
                doc.Selection.Count2 = 1
                doc.Selection.Item2.return_value.Value = body
                fillet = Mock()
                fillet.ObjectsToFillet.Count = 1
                fillet.ObjectsToFillet.Item.return_value.DisplayName = 'Brp:(Pad.1;0:(Brp:(Sketch.1;3)'
                drafts = [Mock(Name=name) for name in ('辐板拔模','辐板拔模第二侧')]
                for draft in drafts:
                    draft.DraftDomains.Item.return_value.DraftAngle.Value = 10.0
                body.Shapes.Count = 2
                body.Shapes.Item.side_effect = lambda key: drafts[key-1] if isinstance(key,int) else fillet
                if failure == 'mirror':
                    doc.Part.MainBody.Shapes.Item.side_effect = RuntimeError('missing mirror')
                else:
                    doc.GetWorkbench.return_value.GetMeasurable.return_value._oleobj_.Invoke.side_effect = RuntimeError('missing neutral measurement')
                with self.assertRaisesRegex(RuntimeError, 'missing'):
                    reference_spoke.update_baffle_width(doc, 60.0)
                self.assertEqual(width.Dimension.Value, 65.0)
                fillet.WithdrawObjectToFillet.assert_not_called()
                doc.Part.Inactivate.assert_not_called()
                doc.Selection.Delete.assert_not_called()
                doc.Part.Update.assert_not_called()

    def test_baffle_width_rejects_invalid_values_before_document_access(self):
        from ai_cad.steering_wheel import reference_spoke
        for value in (0, -1, True, float('nan'), float('inf')):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'positive finite'):
                reference_spoke.update_baffle_width(None, value)

    def test_each_locator_draft_angle_is_read_and_checked(self):
        from ai_cad.steering_wheel import reference_spoke, checks
        step = self.steps[19]
        requested = [step['parameters'][role]['draft']['angle_deg']
                     for role in ('middle', 'baffle', 'rim') for _ in range(2)]
        for changed in (None, *range(6)):
            with self.subTest(changed=changed):
                actual = list(requested)
                if changed is not None:
                    actual[changed] += 1.0
                doc = Mock()
                shape = doc.Part.Bodies.Item.return_value.Shapes.Item.return_value
                shape.DraftDomains.Item.side_effect = [
                    SimpleNamespace(DraftAngle=SimpleNamespace(Value=value)) for value in actual]
                measured = reference_spoke.measure_locator_drafts(doc, step['parameters'])
                self.assertEqual([r['actual_deg'] for r in measured['draft_angles']], actual)
                self.assertEqual(len({r['feature'] for r in measured['draft_angles']}), 6)
                results = checks.evaluate(step, {'up_to_date': 1, **measured})
                self.assertEqual(all(r['passed'] for r in results), changed is None)

    def test_missing_or_nonfinite_locator_angle_remains_technical_error(self):
        from ai_cad.steering_wheel import reference_spoke
        doc = Mock()
        domain = doc.Part.Bodies.Item.return_value.Shapes.Item.return_value.DraftDomains.Item
        domain.return_value = SimpleNamespace(DraftAngle=SimpleNamespace(Value=float('nan')))
        with self.assertRaisesRegex(ValueError, 'Nonfinite'):
            reference_spoke.measure_locator_drafts(doc, self.steps[19]['parameters'])
        domain.side_effect = RuntimeError('missing second draft')
        with self.assertRaisesRegex(RuntimeError, 'missing second draft'):
            reference_spoke.measure_locator_drafts(doc, self.steps[19]['parameters'])

    def test_locator_angle_mismatch_stops_flow_before_downstream(self):
        import copy
        import tempfile
        from ai_cad.steering_wheel import runtime
        step = copy.deepcopy(self.steps[19])
        step.update(inputs={}, parameters={})
        tail = {'id':'tail', 'operation':'datum', 'inputs':{'source':step['output']},
                'parameters':{}, 'output':'tail_output'}
        called = []
        def execute(folder, current, parameters, inputs, path):
            called.append(current['id'])
            path = path.with_suffix('.json')
            path.write_text('{}')
            return path, {'up_to_date':1, 'draft_parameter_mismatches':1}
        with tempfile.TemporaryDirectory() as root, patch.object(runtime.cad_execution, 'execute', side_effect=execute):
            _, state = runtime.start({'steps':[step,tail], 'parameters':{}, 'max_attempts':3}, {}, root)
        self.assertEqual(state['status'], 'check_failed')
        self.assertEqual(called, [step['id']])

    def test_scope_uses_current_stage_only_and_cannot_approve_platform(self):
        from ai_cad.steering_wheel import checks, runtime
        from ai_cad.engineering_report import summary_lines
        import copy
        definition=copy.deepcopy(self.definition)
        steps=definition['steps']
        definition['parameters']['reference_offset_mm']['freeze']={'at':'start','source':'fixture'}
        state=dict(flow=definition,run_id='fixture',revision=1,outputs={},ds_status='not_evaluated',
                   parameters={k:v['default'] for k,v in definition['parameters'].items()})
        outputs=state['outputs']
        for step in steps[:4]:
            outputs[step['output']]=dict(sha256='a'*64,measurements={})
        outputs[steps[0]['output']]['measurements']['geometry']={'A面':{}}
        check=dict(scope='two_pairs_and_column',maximum_pair_deviation_mm=0.,
                   origin_plane_error_mm=0.,pair_drift_mm=[0.,0.],direction_error=0.)
        outputs[steps[1]['output']]['measurements']['symmetry_check']=check
        report=checks.engineering_report(state)
        scope=report['design_scope']
        self.assertEqual(scope['copied_roles'],['A面'])
        self.assertEqual(scope['parameter_locks']['reference_offset_mm']['at'],'start')
        self.assertEqual(scope['frozen_regions'],'not_evaluated')
        self.assertEqual(scope['platform_mirror_approval'],'not_evaluated')
        self.assertIn('样件路线试验',''.join(summary_lines(report)))
        with patch.object(checks,'evaluate',return_value=[]):
            first=runtime.confirmation_report(state,steps[3])
            outputs[steps[15]['output']]=dict(sha256='b'*64,measurements={'symmetry_check':check})
            self.assertEqual(first,runtime.confirmation_report(state,steps[3]))
            outputs[steps[1]['output']]['sha256']='c'*64
            self.assertNotEqual(first,runtime.confirmation_report(state,steps[3]))

    def test_sor_environment_gaps_are_reported_separately_from_tree_checks(self):
        from ai_cad.steering_wheel import checks
        report=checks.engineering_report({'flow':self.definition,'run_id':'fixture','revision':1})
        self.assertEqual({gap['subject'] for gap in report['scope_gaps']},
                         {'管柱实体环境','时钟弹簧及孔位','底罩及固定结构','开关包络约束',
                          '6 点辐条','非对称骨架','HUB 与平台安装接口','变更辐条数量或布局'})
        self.assertEqual(report['total'],8)
        self.assertEqual(report['passed'],0)
        for gap in report['scope_gaps']:
            self.assertEqual(gap['status'],'not_implemented')
            self.assertTrue(gap['requirement']);self.assertTrue(gap['next_action'])

    def test_parameter_preflight_before_cad_and_invalidation(self):
        from ai_cad.steering_wheel import runtime
        defaults = runtime.validated_values(self.definition, {})
        for name, value in [('section12_leather_mm', -1), ('section9_width_mm', 0),
                            ('section12_width_mm', 0), ('section6_width_mm', -1),
                            ('baffle_thickness_mm', 0), ('guide_extension_mm', 0)]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                runtime.validated_values(self.definition, {name:value}, defaults)
        self.assertEqual(runtime.validated_values(self.definition, {'baffle_thickness_mm':9.0}, defaults)['baffle_thickness_mm'], 9.0)
        self.assertEqual(defaults['baffle_thickness_mm'], 8.4)

    def setUp(self):
        self.definition=json.loads((Path(__file__).resolve().parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        self.steps=flow.ordered_steps(self.definition)

    def test_new_input_search_records_actual_distance_and_can_override_to_original_default(self):
        from tempfile import TemporaryDirectory
        from ai_cad.steering_wheel import runtime
        definition=self.definition
        symmetry,search,guide=[definition['steps'][i] for i in (1,2,4)]
        symmetry['inputs']={}
        guide['inputs']={'source':search['output']}
        # 独立算法夹具，正式新件的来源门禁由 test_design_sources 覆盖。
        definition.update(id='fixture-search-distance',steps=[symmetry,search,guide],external_objects={},input_roles={},
                          engineering_checks=['Q02'],design_policy={'new_input':True})
        for step in definition['steps']:
            step.pop('checks',None)
            step.update(engineering_rules=[],requires_confirmation=step is search)
        def simulate(folder,step,parameters,inputs,path):
            path.write_text(step['id'])
            if step['id']==symmetry['id']:
                return path,dict(point_mm=[0,0,0],normal=[0,1,0])
            return path,dict(offset_mm=parameters['offset_mm'])
        key='reference_offset_mm'
        with TemporaryDirectory() as tmp,patch.object(runtime.cad_execution,'execute',side_effect=simulate):
            folder,state=runtime.start(definition,{},tmp)
            self.assertEqual(state['status'],'waiting_confirmation',state.get('error'))
            actual=state['outputs'][search['output']]['measurements']['offset_mm']
            self.assertNotEqual(actual,300)
            self.assertEqual(state['attempts'][0][key],300)
            self.assertEqual(state['parameters'][key],actual)
            self.assertEqual(flow.effective_attempts(state)[0][key],actual)
            with self.assertRaisesRegex(ValueError,'already attempted'):
                runtime.plan_resume(state,{key:actual})
            state=runtime.resume(folder,state['revision'],{key:300})
            self.assertEqual(state['status'],'waiting_confirmation',state.get('error'))
            self.assertEqual(state['attempt_budget']['parameter_retries'],1)
            self.assertEqual(state['outputs'][search['output']]['measurements']['offset_mm'],300)
            self.assertEqual(state['parameter_sources'][key],'revision')

    def test_new_input_waits_before_first_use_and_records_explicit_sample_equal_trial(self):
        import tempfile
        from copy import deepcopy
        from ai_cad.steering_wheel import runtime, design_parameters
        from clients.plugin_panel import action_states
        definition=deepcopy(self.definition)
        asset=next(iter(definition['external_objects'].values()))
        asset['path']='relocated.CATPart'
        design_parameters.configure_design(self.definition,definition,{})
        self.assertFalse(definition['design_policy']['new_input'])
        asset['sha256']='a'*64
        design_parameters.configure_design(self.definition,definition,{})
        self.assertTrue(definition['design_policy']['new_input'])
        steps=[]
        for s in (self.steps[2],self.steps[8]):
            item=dict(s,inputs={},engineering_rules=[])
            item.pop('checks')
            steps.append(item)
        # 仅测试补值与恢复；夹具没有 02 基准、05 选边和 07/08 几何。
        steps[0]['operation']='datum'
        definition['parameters']['reference_offset_mm']['min']=1e-6
        steps[1].update(id='material_trial',operation='datum')
        definition.update(steps=steps,input_roles={},external_objects={},engineering_checks=['Q02'])
        def simulate(folder,step,parameters,inputs,path):
            path.write_text(step['id'])
            return path,{}
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime.cad_execution,'execute',side_effect=simulate) as cad:
            folder,state=runtime.start(definition,{'reference_offset_mm':300},tmp)
            self.assertEqual(state['status'],'waiting_parameter',state.get('error'))
            self.assertFalse(cad.called)
            self.assertEqual(state['pending_parameter']['parameter'],'reference_offset_mm')
            self.assertTrue(action_states('ai',{'state':state})['continue'])
            revision=state['revision']
            with self.assertRaises(ValueError):
                runtime.resume(folder,revision,{'section12_mat_mm':2})
            with self.assertRaises(ValueError):
                runtime.resume(folder,revision,{'reference_offset_mm':-1})
            with self.assertRaises(ValueError):
                runtime.resume(folder,revision-1,{'reference_offset_mm':300})
            state=runtime.resume(folder,revision,{'reference_offset_mm':300})
            self.assertEqual(cad.call_count,1)
            first=state['engineering_report']['design_decisions'][0]
            self.assertEqual(first['bindings']['reference_offset_mm']['origin'],'explicit_trial')
            for _ in range(3):
                self.assertEqual(state['status'],'waiting_parameter')
                key=state['pending_parameter']['parameter']
                self.assertEqual(cad.call_count,1)
                state=runtime.resume(folder,state['revision'],{key:state['parameters'][key]})
            self.assertEqual(state['status'],'completed',state.get('error'))
            self.assertEqual(cad.call_count,2)
            self.assertEqual(state['attempt_budget']['remaining'],3)
            self.assertEqual(state['engineering_report']['design_decisions'][0],first)
            self.assertNotIn('pending_parameter',state)

    def test_guide_crossing_uses_retained_endpoints_and_current_axis(self):
        from copy import deepcopy
        from ai_cad.steering_wheel import design_parameters, checks
        definition=deepcopy(self.definition)
        design_parameters.configure_design(self.definition,definition,{})
        step=definition['steps'][4]
        guides={k:{'samples_mm':[0,y0,0,0,3,0,0,y1,0]}
                for k,y0,y1 in [('nine',1,2),('twelve',7,2),('six',2,8)]}
        basis=dict(origin_mm=[0,5,0],y=[0,-1,0])
        def evaluate():
            values=design_parameters.crossing_measurements(basis,guides,step['parameters'])
            return checks.evaluate(step,dict(values,up_to_date=1))
        self.assertTrue(all(r['passed'] for r in evaluate()))
        for y in (5,4):
            guides['six']['samples_mm'][7]=y
            self.assertEqual([r['measurement'] for r in evaluate() if not r['passed']],['six_crossing_mm'])
        guides['nine']['samples_mm'][7]=6
        with self.assertRaises(ValueError):
            evaluate()

    def test_baffle_width_change_requires_separate_matching_approval(self):
        from ai_cad.steering_wheel import runtime
        import tempfile
        steps=[]
        for i in (16,18,19):
            item=dict(self.steps[i],inputs={'source':self.steps[18]['output']} if i==19 else {},engineering_rules=[])
            item.pop('checks')
            steps.append(item)
        definition=dict(self.definition,steps=steps,external_objects={},input_roles={},engineering_checks=['Q02'])
        def simulate(folder,step,parameters,inputs,path):
            path.write_text(step['id'])
            return path,{'width_mm':65.0}
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime.cad_execution,'execute',side_effect=simulate) as cad:
            folder,state=runtime.start(definition,{},tmp)
            self.assertEqual(state['status'],'waiting_confirmation',state.get('error'))
            pending=state['pending_confirmation']
            args=folder,state['revision'],pending['fingerprint'],'reviewer'
            change=pending['width_change']
            self.assertEqual((change['before_mm'],change['after_mm']),(65,60))
            for wrong in (None,dict(change,after_mm=61),dict(change,profile_sha256='stale')):
                with self.assertRaisesRegex(ValueError,'宽度'):
                    runtime.confirm(*args,width_change=wrong)
                self.assertEqual(cad.call_count,2)
            final=runtime.confirm(*args,width_change=change)
            self.assertEqual(final['status'],'completed',final.get('error'))
            self.assertEqual(final['confirmations']['baffle_assembly']['width_change'],change)
            self.assertEqual(cad.call_count,3)

    def test_internal_parameters_are_scoped_trials_and_do_not_overwrite_sample(self):
        from ai_cad.steering_wheel import runtime
        import tempfile,math
        subset=[]
        for i in (4,10,19):
            inputs = {'source':self.steps[10]['output']} if i==19 else {}
            step=dict(self.steps[i],inputs=inputs,engineering_rules=[])
            step.pop('checks')
            subset.append(step)
        definition=dict(self.definition,id='fixture-embedded-trials',steps=subset,input_roles={},external_objects={},engineering_checks=['Q02'],
                        design_policy={'new_input':True,'explicit_trials':{}})
        def simulate(folder,step,parameters,inputs,path):
            path.write_text(step['id'])
            return path,{}
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime.cad_execution,'execute',side_effect=simulate) as cad:
            folder,state=runtime.start(definition,{},tmp)
            trials={'guide_extension_mm':6,'twelve_cut_1':0.55,'six_cut_1':0.54,'nine_cut_1':0.3,'nine_cut_2':0.7,
                    'middle_position_u_mm':132,'middle_position_v_mm':63,'middle_angle_deg':45}
            trials.update({'section6_signed_'+str(i+1):v for i,v in enumerate([-5,6,-7,5,-6])})
            while trials:
                self.assertEqual(state['status'],'waiting_parameter',state.get('error'))
                name=state['pending_parameter']['parameter']
                for bad in {'nine_cut_2':[0.2],'section6_signed_1':[0],'middle_position_u_mm':[-1],
                            'middle_angle_deg':[float('nan')]}.get(name,[]):
                    with self.assertRaises(ValueError):
                        runtime.resume(folder,state['revision'],{name:bad})
                state=runtime.resume(folder,state['revision'],{name:trials.pop(name)})
            self.assertEqual(state['status'],'completed',state.get('error'))
            self.assertEqual(cad.call_count,3)
            self.assertEqual(cad.call_args_list[1].args[2]['offsets_mm'],[-5,6,-7,5,-6])
            spec=cad.call_args.args[2]['middle']
            self.assertEqual(spec['start_mm'],[-132,63])
            self.assertAlmostEqual(math.dist(spec['start_mm'],spec['end_mm']),25)
            self.assertEqual(self.steps[19]['parameters']['middle']['position_u_mm'],130)
            self.assertEqual(state['attempt_budget']['remaining'],3)
            self.assertEqual(len(state['embedded_trials']),12)

    def test_design_index_covers_source_rows_details_and_live_workflow(self):
        root=Path(__file__).resolve().parents[1]
        index=json.loads((root/'migration/design-derivation-index.json').read_text(encoding='utf8'))
        catalog=json.loads((root/'src/ai_cad/capabilities.json').read_text(encoding='utf8'))
        expected={row['id']:row['tree_row'] for row in catalog['requirements'] if row['id'].isdigit()}
        sources=index['sources']
        self.assertEqual(len(sources),148)
        self.assertEqual({key:r['tree_row'] for key,r in sources.items()},expected)
        self.assertEqual(sorted(d['row'] for r in sources.values() for d in r['details']),list(range(2,257)))
        self.assertEqual(sources['0017']['audit_target'],'Q02')
        self.assertEqual(sources['0052']['details'][0]['kind'],'reserve_plus_half_thickness')
        def numeric(value,path=''):
            if isinstance(value,dict):
                for field,item in value.items():
                    yield from numeric(item,path+'/'+field.replace('~','~0').replace('/','~1'))
            elif isinstance(value,list):
                for item in value:
                    yield from numeric(item,path+'/*')
            elif type(value) in (int,float,bool):
                yield path
        self.assertEqual(list(index['steps']),[s['id'] for s in self.steps])
        for r in sources.values():
            self.assertFalse(set(r['related_steps'])-index['steps'].keys())
        for s in self.steps:
            entry=index['steps'][s['id']]
            self.assertEqual(entry['operation'],s['operation'])
            self.assertEqual(entry['public_bindings'],[list(pair) for pair in flow._binding_paths(s['parameters'])])
            self.assertEqual(entry['embedded_numeric_paths'],sorted(set(numeric(s['parameters']))))

    def test_parameter_register_exact_coverage_and_live_classification(self):
        import csv
        from tools import classify_armature_parameters as reg
        with reg.DEST.open(encoding='utf-8-sig',newline='') as stream:
            reader=csv.reader(stream)
            self.assertEqual(tuple(next(reader)),reg.HEADER)
            rows=list(reader)
        self.assertTrue(all(len(r)==len(reg.HEADER) and all(r) for r in rows))
        details=[r for r in rows if r[0]=='特征参数明细']
        filtered=[r for r in rows if r[0]=='参数筛选记录']
        self.assertEqual([int(r[1].split()[0]) for r in details],list(range(2,257)))
        self.assertEqual([int(r[1].split()[0]) for r in filtered],list(range(2,343)))
        self.assertTrue(all(r[7]==reg.READ for r in filtered))
        self.assertEqual(len({r[1].split('步')[-1] for r in details}),148)
        self.assertEqual(sum(r[6]=='引用、容器或结果' for r in details),104)
        review=reg.review()
        for row in details:
            i=int(row[1].split()[0])
            if i in review:
                self.assertEqual(row[6:9],[review[i][1],reg.authority(i),review[i][2]])
        product=rows[len(details)+len(filtered):]
        self.assertEqual([r[:9] for r in product],[list(map(str,r)) for r in reg.product_rows(self.definition)])
        self.assertEqual(set(reg.PUBLIC),set(self.definition['parameters']))
        for step in self.steps:
            actual={r[1]:r[4] for r in product if r[0]=='流程内嵌' and r[2]==step['id']}
            expected={p:str(v) for p,v,_ in reg.leaves(step['parameters'])}
            self.assertEqual(actual,expected)
        with self.assertRaisesRegex(ValueError,'未分类字段'):
            reg.classify('spoke_locators','/middle/new_parameter',{})
        for i in (69,72,107,121,122):
            self.assertEqual(details[i-2][7],reg.READ)
        self.assertEqual(details[249-2][7],reg.AUTO)
        self.assertEqual(details[93-2][7],reg.PENDING)

    def test_parameter_review_accounts_for_each_detail_once_under_its_source(self):
        folder = Path(__file__).resolve().parents[1] / 'migration'
        index = json.loads((folder / 'design-derivation-index.json').read_text(encoding='utf8'))
        expected = {d['row']: step for step, source in index['sources'].items()
                    for d in source['details'] if d['kind'] != 'reference_or_container'}
        review = (folder / 'parameter-review.md').read_text(encoding='utf8')
        covered = set()
        for line in review.splitlines():
            if not line.startswith('| ') or not line[2].isdigit():
                continue
            cells = [s.strip() for s in line.split('|')[1:-1]]
            self.assertEqual(len(cells), 4)
            rows, steps, category, rationale = cells
            self.assertTrue(category and rationale)
            actual = set()
            for interval in rows.split(','):
                bounds = list(map(int, interval.split('–')))
                self.assertLessEqual(bounds[0], bounds[-1])
                for row in range(bounds[0], bounds[-1]+1):
                    self.assertNotIn(row, covered)
                    covered.add(row)
                    actual.add(expected[row])
            self.assertEqual(actual, set(steps.split(',')), line)
        self.assertEqual(covered, set(expected))

    def test_design_decisions_are_bound_to_current_outputs_after_resume(self):
        import io
        import tempfile
        from openpyxl import load_workbook
        from pypdf import PdfReader
        from ai_cad.steering_wheel import runtime
        from ai_cad import engineering_report, report_files
        from clients.plugin_panel import report_text

        subset=[]
        for step in (self.steps[8],self.steps[16],self.steps[17]):
            subset.append(dict(step, inputs={}, engineering_rules=[]))
            subset[-1].pop('checks')
        definition = dict(self.definition, steps=subset, input_roles={}, external_objects={}, engineering_checks=['Q02'])
        def simulate(folder, step, parameters, inputs, path):
            checkpoint=runtime.read(folder/'state.json')
            self.assertEqual(checkpoint['executions'][-1]['phase'],'in_flight')
            self.assertIn('derived',checkpoint['executions'][-1]['design_decision'])
            path.write_text(json.dumps(parameters),encoding='utf8')
            return path,{}
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime.cad_execution,'execute',simulate):
            folder,start=runtime.start(definition,{'section12_mat_mm':2.0,'baffle_thickness_mm':9.0},tmp)
            self.assertEqual(start['status'],'completed', start.get('error'))
            evidence=start['engineering_report']['design_decisions']
            self.assertEqual(evidence[0]['bindings']['section12_mat_mm']['origin'],'submitted')
            self.assertEqual(evidence[0]['bindings']['section12_foam_mm']['origin'],'default')
            self.assertEqual(evidence[0]['derived']['value_mm'],[-6.2]*4+[6.2])
            self.assertEqual(evidence[1]['derived']['value_mm'],7.5)
            final=runtime.resume(folder,start['revision'],{'baffle_thickness_mm':8.4})
            self.assertEqual(final['status'],'completed')
            report=final['engineering_report']
            records=report['design_decisions']
            self.assertEqual(len(records),3)
            self.assertEqual(records[0],evidence[0])
            self.assertEqual(records[1]['bindings']['baffle_thickness_mm']['origin'],'revision')
            self.assertEqual([item['derived']['value_mm'] for item in records[1:]],[7.2,4.2])
            self.assertEqual(final['executions'][1]['design_decision']['derived']['value_mm'],7.5)
            self.assertIsNone(report['pass_rate'])
            book=load_workbook(io.BytesIO(report_files.workbook(report,'evidence')),read_only=True)
            excel=' '.join(str(v) for tab in book for row in tab.values for v in row)
            book.close()
            pdf=PdfReader(io.BytesIO(report_files.pdf(report,'evidence')))
            for view in (engineering_report.render_html(report,'state.json'),report_text([report]),
                         excel,''.join(p.extract_text() for p in pdf.pages)):
                self.assertIn('辐板中性面设计偏置',view)
                self.assertIn('改参提交',view)
                self.assertIn('7.2',view)
                self.assertNotIn('7.5 mm',view)

    def test_every_public_binding_is_traced_and_unresolved_signs_are_not_derived(self):
        from ai_cad.steering_wheel import design_parameters as dp
        values={key:item['default'] for key,item in self.definition['parameters'].items()}
        state=dict(flow=self.definition,parameters=values,parameter_sources=dict.fromkeys(values,'default'))
        decisions=[dp.trace(s,flow.resolve(s['parameters'],values),state) for s in self.steps]
        self.assertEqual({n for d in decisions for n in d.get('bindings',{})},set(values))
        self.assertNotIn('derived',decisions[10])
        self.assertEqual(dp.wrap_offsets(dict(leather=1,mat=2,foam=4)),[-7]*4+[7])
        with self.assertRaises(ValueError):
            dp.baffle_dimensions(dict(thickness_mm=9,bottom_reserved_thickness_mm=3,plane_offset_mm=7.2))

    def test_spoke_control_preserves_physical_endpoints_when_catalogue_reverses(self):
        from tests.cad.verify_variant_flow import spoke_control
        from ai_cad.guide_chain import spoke_anchor_points
        a = dict(samples_mm=[0,-1,0,0,-2,0,0,-3,0], length_mm=2)
        b = dict(samples_mm=[0,1,0,0,2,0,0,3,0], length_mm=2)
        ref = dict(edges=[a,b], anchor_endpoints=[dict(edge=1,endpoint=1),dict(edge=0,endpoint=0)])
        reverse = dict(samples_mm=[0,-6,0,0,-4,0,0,-2,0], length_mm=4)
        other = dict(reverse,samples_mm=[0,-6,0,0,-4,1,0,-2,0])
        chosen = spoke_control(ref,[b,other,reverse],2)
        self.assertEqual(spoke_anchor_points(chosen['edges'],chosen['anchor_endpoints']),[[0,3,0],[0,-2,0]])
        self.assertEqual(ref['anchor_endpoints'][1]['endpoint'],0)
        for pool in ([b,other], [reverse,b,reverse]):
            with self.assertRaisesRegex(ValueError,'ambiguous'):
                spoke_control(ref,pool,2)

    def test_g4_independent_halves_are_copied_in_the_active_body_before_join(self):
        from tests.cad import verify_geometry_variants as variants
        doc=Mock()
        part=doc.Part
        factory=part.HybridShapeFactory
        body=part.HybridBodies.Add.return_value
        part.CreateReferenceFromObject.side_effect=lambda feature: feature
        halves=[Mock(),Mock()]
        factory.AddNewHybridSplit.side_effect=halves
        copies=[]
        def duplicate(source):
            self.assertIs(part.InWorkObject,body)
            self.assertIs(source,halves[len(copies)])
            part.UpdateObject.assert_any_call(source)
            copies.append(Mock())
            return copies[-1]
        factory.AddNewSurfaceDatum.side_effect=duplicate
        with patch.object(variants,'resolve_object'):
            variants.build(doc,[], 'G4', -25, separate_datums=True)
        self.assertEqual(len(copies),2)
        factory.AddNewJoin.assert_called_once_with(*copies)
        factory.AddNewJoin.return_value.SetSimplify.assert_called_once_with(False)
        factory.AddNewAffinity.assert_not_called()
        with self.assertRaisesRegex(ValueError,'require G4'):
            variants.build(doc,[], 'G3', 0, separate_datums=True)

    def test_g4_control_distinguishes_final_split_and_rejoined_surface(self):
        from tests.cad.verify_variant_flow import guide_control
        from tests.cad.verify_geometry_variants import final_guide_edges
        import math
        import copy
        def edge(a,b):
            return {'samples_mm':[0,a,a,0,(a+b)/2,(a+b)/2,0,b,b],
                    'length_mm':math.sqrt(2)*abs(a-b)}
        first, second, bottom=edge(10,8),edge(6,8),edge(6,2)
        top=edge(10,6)
        fixture={'variant':'G4','cut_y_mm':8.}
        oracle={'guide_selections':{'twelve':[top,bottom]}}
        choices,evidence=guide_control(fixture,oracle,[second,bottom,first],True)
        self.assertEqual(choices['twelve'],[first,second,bottom])
        self.assertEqual(evidence['edge_counts_per_reference']['twelve'],[2,1])
        self.assertEqual(evidence['twelve_first'],'retained_split')
        self.assertEqual(guide_control(fixture,oracle,[bottom,top])[1]['twelve_first'],'rejoined')
        with self.assertRaisesRegex(ValueError,'rejoined'):
            guide_control(fixture,oracle,[bottom,top],True)
        with self.assertRaisesRegex(ValueError,'Both'):
            final_guide_edges(top,[first,second,top],8)
        for pool in ([first,second,second],[first],[first,dict(second,length_mm=5)]):
            with self.assertRaisesRegex(ValueError,'ambiguous'):
                final_guide_edges(top,pool,8)
        with self.assertRaisesRegex(ValueError,'ambiguous'):
            final_guide_edges(top,[first,second],7)
        changed=copy.deepcopy(fixture)
        changed['final_topology']='rejoined'
        with self.assertRaisesRegex(ValueError,'disagree'):
            guide_control(changed,oracle,[first,second,bottom])

    def test_panel_split_requires_live_unique_cut_and_matching_selection(self):
        import tempfile
        from tests.cad import verify_variant_flow as variant
        def edge(a, b):
            return dict(samples_mm=[0,a,a,0,(a+b)/2,(a+b)/2,0,b,b], length_mm=abs(a-b)*2**.5)
        fixture = dict(final_path=[edge(6,8),edge(10,8)], cut_y_mm=8, original_length_mm=4*2**.5)
        pool = [edge(8,6),edge(8,10)]
        split = variant.retained_portions(fixture,pool)
        self.assertEqual(split,[1,0])
        for invalid in (pool[:1],pool+pool,pool+[edge(10,6)],[edge(10,6)]):
            with self.assertRaises(ValueError):
                variant.retained_portions(fixture,invalid)
        for cut in (7,11):
            with self.assertRaises(ValueError):
                variant.retained_portions(dict(fixture,cut_y_mm=cut),pool)
        choose = Mock(return_value={'twelve':pool})
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError,'both split'):
            variant.panel_choices(pool, {}, {}, None, Path(tmp), choose, split)
        choose.assert_called_once()

    def test_empty_panel_stops_at_cancel_and_records_only_confirmed_groups(self):
        import tempfile
        from tests.cad import verify_variant_flow as variant
        groups = ['guide_selections','spoke_selections','section_selections']
        for index, key in enumerate(groups):
            choose = Mock(side_effect=[{'twelve':[]}] * index + [None])
            with tempfile.TemporaryDirectory() as tmp, patch.object(variant,'section_catalogue',
                    return_value=([],{})) as preview, patch.object(variant,'guide_control',
                    side_effect=AssertionError):
                current = {}
                with self.assertRaisesRegex(ValueError,key):
                    variant.panel_choices([],current,{},None,Path(tmp),choose)
                self.assertEqual(preview.call_count,int(index==2))
                self.assertEqual(list(current),groups[:index])
                progress = Path(tmp)/'selection-progress.json'
                self.assertEqual(progress.exists(),bool(index))
                if index:
                    self.assertEqual(variant.runtime.read(progress)['confirmed'],current)

    def test_empty_panel_rejects_prefilled_geometry_before_connect(self):
        import tempfile
        from tests.cad import verify_variant_flow as variant
        connect = Mock(side_effect=AssertionError)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            variant.save(folder/'result.json',{'phase':'catalogue_complete'})
            variant.save(folder/'empty.json',dict(sources={},bindings={},guide_selections={}))
            with self.assertRaisesRegex(ValueError,'empty geometry'):
                variant.from_empty(folder,{},connect,False,folder,None)
        connect.assert_not_called()

    def test_section_evidence_binds_catalogue_direction_and_readback_to_input(self):
        import copy
        import tempfile
        from tests.cad import verify_variant_flow as variant
        from ai_cad.steering_wheel import section_sources
        curves = variant.runtime.read(Path(__file__).parent/'fixtures/section_sources_sample.json')['curves']
        binding = dict(sources={'surface':{'sha256':'variant'}},bindings={'A面':{'source':'surface'}},
                       required_roles={'A面':'surface'})
        state = {'flow':{'input_snapshot':dict(binding,section_selections=curves)},
                 'outputs':{'section_sources_part':{'measurements':{'curves':curves,'up_to_date':1},'sha256':'part'}}}
        original = dict(input_snapshot=binding,candidates=list(reversed(list(curves.values()))),
                        roles=list(section_sources.CURVE_NAMES))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'sections.json'
            for fault in ('none','hash','source','binding','duplicate','reverse','readback'):
                preview = copy.deepcopy(original)
                task = copy.deepcopy(state)
                if fault=='source': preview['input_snapshot']['sources']['surface']['sha256']='other'
                if fault=='binding': preview['input_snapshot']['bindings']['A面']['source']='other'
                if fault=='duplicate': preview['candidates'].append(preview['candidates'][0])
                if fault=='reverse':
                    edge = preview['candidates'][0]
                    a = edge['samples_mm']
                    edge['samples_mm'] = a[6:]+a[3:6]+a[:3]
                if fault=='readback':
                    actual = copy.deepcopy(curves)
                    actual['Section6Source1']['length_mm'] += .01
                    task['outputs']['section_sources_part']['measurements']['curves']=actual
                variant.save(path, preview)
                digest = variant.runtime.digest(path)
                if fault=='hash': path.write_bytes(path.read_bytes()+b' ')
                if fault=='none':
                    check = variant.verify_section_evidence(path,digest,task)
                    self.assertEqual(len(check['index_by_role']),10)
                    self.assertEqual(check['section_sources_sha256'],'part')
                else:
                    with self.subTest(fault=fault), self.assertRaises(ValueError):
                        variant.verify_section_evidence(path,digest,task)

    def test_variant_preview_keeps_whole_catalogue_for_its_own_input(self):
        from tests.cad import verify_variant_flow as variant
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = {'sha256':'variant'}
            fixture = dict(phase='catalogue_complete',negative_y_ratio=1,source=source,original_sha256='base')
            empty = dict(sources={'a':source},bindings={'A面':{'source':'a'}})
            oracle = dict(sources={'a':{'sha256':'base'}},bindings=empty['bindings'],
                          spoke_selections={},section_selections={})
            for name,row in [('result',fixture),('empty',empty),('edges',[])]:
                variant.save(folder/(name+'.json'),row)
            preview = {'input_snapshot':empty,'candidates':[{'candidate_id':'unused'}]}
            with patch.object(variant,'guide_control',return_value=({},dict(twelve_first='rejoined'))), patch.object(
                    variant.input_bindings,'compile_workflow',return_value=({'input_snapshot':empty},None)), patch.object(
                    variant.input_catalog,'section_curves',return_value=preview):
                _,result = variant.select(folder,oracle,self.definition,Mock(),output=folder)
                saved = folder/'section-catalog.json'
                self.assertEqual(variant.runtime.read(saved),preview)
                self.assertEqual(result['section_catalog_sha256'],variant.runtime.digest(saved))
                preview['input_snapshot'] = {}
                with self.assertRaisesRegex(ValueError, 'another input'):
                    variant.select(folder,oracle,self.definition,Mock(),output=folder)
                self.assertEqual(result['section_catalog_sha256'],variant.runtime.digest(saved))

    def test_g4_control_rejects_catalogue_change_before_cad(self):
        from tests.cad.verify_variant_flow import select
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            oracle={'bindings':{'A面':{'source':'a'}},'sources':{'a':{'sha256':'control'}}}
            fixture={'phase':'catalogue_complete','negative_y_ratio':1,'original_sha256':'control',
                     'source':{'sha256':'new'},'catalog_sha256':'changed'}
            for name,row in [('result',fixture),('empty',dict(oracle,sources={'a':fixture['source']})),('edges',[])]:
                (folder/(name+'.json')).write_text(json.dumps(row),encoding='utf8')
            connect=Mock()
            with self.assertRaisesRegex(ValueError,'catalogue changed'):
                select(folder,oracle,self.definition,connect,True)
            connect.assert_not_called()

    def test_all_spoke_steps_consume_generated_predecessors(self):
        self.assertEqual(len(self.steps),23)
        self.assertEqual(set(self.definition['external_objects']),{'design_source','switch_environment'})
        for index in range(19,22):
            self.assertEqual(self.steps[index]['inputs']['source'],self.steps[index-1]['output'])
        self.assertEqual([s['id'] for s in self.steps if s.get('requires_confirmation')],['origin','rim_finish','baffle_assembly','switch_clearance'])

    def test_tension_change_retains_twenty_upstream_steps(self):
        plan=flow.rebuild_plan(self.definition,{'first_spline_start_tension'},[s['id'] for s in self.steps])
        self.assertEqual(plan['execute'],['spoke_bridges','spoke_assembly','switch_clearance'])
        self.assertEqual(len(plan['retained']),20)

    def test_locator_specs_have_no_legacy_support_fallback(self):
        parameters=self.steps[19]['parameters']
        for name,boundary in [('middle','boundary'),('rim','boundary'),('baffle','boundary_sources')]:
            for spec in [parameters[name],parameters[name][boundary]]:
                self.assertIn('support_binding',spec)
                self.assertNotIn('frame',spec)
                self.assertNotIn('plane_reference',spec)
        self.assertNotIn('source_face_pairs',parameters['middle']['boundary'])
        self.assertNotIn('a_face_pairs',parameters['baffle']['boundary_sources'])
        self.assertIn('profile_lines',parameters['rim'])

    def test_switch_measurement_consumes_final_armature_without_invented_limit(self):
        step=self.steps[-1]
        self.assertEqual(step['inputs'],{'first':self.steps[-2]['output'],'second':'switch_environment'})
        self.assertEqual(step['parameters']['second_binding'],'switch_envelope')
        self.assertNotIn('check',step)
        self.assertNotIn('checks',step)

    def test_whole_fill_uses_assembled_volume_and_propagates_dependencies(self):
        import copy
        from ai_cad.proposal_service import _trial_basis
        from ai_cad.steering_wheel import design_parameters as dp, wheel_search, checks
        from ai_cad.engineering_report import design_lines
        record=dict(request=dict(requirement='整轮骨架尽可能填满，整轮到A面最小间距为0.5毫米，中间段到A面最小间距为0.9毫米'),
                    purpose='start',input_snapshot={},review_history=[],proposal=dict(decision='propose',parameters={}))
        basis=_trial_basis(record,self.definition)
        changed=copy.deepcopy(self.definition)
        dp.configure_design(self.definition,changed,basis)
        policy=changed['design_policy']
        self.assertFalse(policy['new_input'])
        self.assertEqual(policy['wheel_limits_mm'],{'A面':.5})
        self.assertEqual(policy['middle_limits_mm'],{'A面':.9})
        steps=changed['steps']
        plan=flow.rebuild_plan(changed,{'first_spline_start_tension'},[s['id'] for s in steps])
        self.assertEqual(plan['invalidated'][0],'spoke_locators')
        self.assertEqual(checks.rules_for(steps[19])[-1]['measurement'],'wheel_feasible')
        limits={'A面':.5,'开关包络':.02}
        first=dict(volume_mm3=10,wheel=dict(volume_mm3=20,A面=.6,开关包络=.1))
        best=dict(volume_mm3=9,wheel=dict(volume_mm3=21,A面=.5,开关包络=.02))
        bad=dict(volume_mm3=11,wheel=dict(volume_mm3=25,A面=.49,开关包络=.1))
        self.assertIs(wheel_search.select([first,best,bad,{}],limits),best)
        self.assertIsNone(wheel_search.select([bad],limits))
        with self.assertRaises(ValueError):
            wheel_search.verify(first['wheel'],best['wheel'],limits)
        search=dict(status='wheel_limits_not_met',applied=False,trials=[],wheel_trials=[bad])
        self.assertIn('未采用',''.join(design_lines([dict(wheel_limits_mm=limits,middle_search=search)])))
        for invalid in ('整轮尽可能填满，中间段尽可能填满','整轮到A面最小间距为1毫米'):
            record['request']['requirement']=invalid
            with self.assertRaises(flow.ParameterPolicyError):
                _trial_basis(record,self.definition)

    def test_material_sources_and_six_direction_conflict_stay_separate(self):
        import copy
        from ai_cad.steering_wheel import design_parameters as dp,material_sections as ms
        definition=copy.deepcopy(self.definition)
        definition['design_policy']={'new_input':True}
        values={k:v['default'] for k,v in definition['parameters'].items()}
        sources=dp.initial_sources(definition,{},values)
        self.assertEqual(sources['section12_mat_mm'],'tree_v42')
        self.assertEqual(sources['baffle_thickness_mm'],'tree_v45')
        state=dict(flow=definition,parameter_sources=sources,parameters=values)
        self.assertIsNone(dp.missing_trial(state,self.steps[8]))
        self.assertEqual(dp.missing_trial(state,self.steps[10])['parameter'],'section6_signed_1')
        values['section12_mat_mm']=3.
        self.assertEqual(dp.initial_sources(definition,{},values)['section12_mat_mm'],'default')
        self.assertEqual(ms.stack('V44')['total_mm'],6.2)
        self.assertEqual(ms.stack('V83')['total_mm'],6.2)
        evidence=dict(signed_offsets_mm=[-6.2,6.2,-6.2,6.2,-6.5],reopened_verified=True)
        row=ms.audit([dict(id='Q05',offset_evidence=[evidence])])[0]
        self.assertEqual(len(row['construction']),5)
        self.assertFalse(row['construction'][-1]['consistent'])
        self.assertIn('冲突',row['skipped_decision'])
        evidence['reopened_verified']=False
        self.assertFalse(ms.construction_checks(dict(id='Q05',offset_evidence=[evidence])))

    def test_local_fill_uses_user_limits_and_distinct_technical_guards(self):
        import copy
        from ai_cad.proposal_service import _trial_basis
        from ai_cad.steering_wheel import design_parameters as dp
        from ai_cad.engineering_report import design_lines
        record=dict(request=dict(requirement='中间段到A面最小间距为0.9毫米，中间段尽可能填充满'),
                    purpose='start',input_snapshot={},review_history=[],
                    proposal=dict(decision='propose',parameters={},reason='开关间距改成4毫米'))
        basis=_trial_basis(record,self.definition)
        self.assertEqual(basis,dict(middle_priority='volume_mm3',middle_limits_mm={'A面':.9}))
        changed=copy.deepcopy(self.definition)
        dp.configure_design(self.definition,changed,basis)
        policy=changed['design_policy']
        self.assertFalse(policy['new_input'])
        self.assertEqual(policy['middle_guards_mm'],{'开关包络':1e-5})
        step=changed['steps'][19]
        self.assertIn('技术分离',step['checks'][-1]['source'])
        datum=dict(sha256='basis',measurements=dict(reopened_verified=True,
            middle_height=dict(status='measured',height_mm=110)),
            design_decision=dict(derived=dict(target='line_limits_mm',operands_mm=dict(signed_seed=-190))))
        state=dict(flow=changed,outputs={self.steps[3]['output']:datum},parameters={'baffle_thickness_mm':8.4})
        params,decision=dp.prepare(step,copy.deepcopy(step['parameters']),state,{'source':{'sha256':'part'}})
        self.assertTrue(params['search_middle_position'])
        self.assertEqual(params['middle_limits_mm'],{'A面':.9,'开关包络':1e-5})
        self.assertEqual(decision['bindings']['middle_angle_deg']['origin'],'angle_seed')
        text=''.join(design_lines([decision]))
        for label in ('技术分离','实体体积','底罩取角依据待核'):
            self.assertIn(label,text)
        state['embedded_trials']={'middle_position_u_mm':130}
        with self.assertRaisesRegex(ValueError,'位置已锁定'):
            dp.prepare(step,copy.deepcopy(step['parameters']),state,{'source':{'sha256':'part'}})
        for invalid in ('尽可能填满','中间段尽可能填满，优先增大中间段到A面的最小间距'):
            record['request']['requirement']=invalid
            with self.assertRaises(flow.ParameterPolicyError):
                _trial_basis(record,self.definition)

    def test_middle_limits_are_user_owned_and_gate_the_locator_output(self):
        import copy
        from ai_cad.proposal_service import _trial_basis
        from ai_cad.parameter_intent import middle_limits
        from ai_cad.steering_wheel import design_parameters,checks,middle_search
        text='创建骨架，中间段到 A 面最小间距为 0.9 毫米；辐条中间段与开关包络的间距至少0.02mm。'
        record=dict(request=dict(requirement=text),purpose='start',input_snapshot={},
                    review_history=[],proposal=dict(decision='propose',parameters={},reason='模型建议0.01'))
        basis=_trial_basis(record,self.definition)
        limits=basis['middle_limits_mm']
        self.assertEqual(limits,{'A面':0.9,'开关包络':0.02})
        for invalid in ['中间段到A面间距0.9毫米','中间段到A面最小间距为0毫米',
                        text+'中间段到A面最小间距为1毫米','不要中间段到A面最小间距为1毫米']:
            with self.assertRaises(flow.ParameterPolicyError):
                middle_limits(invalid)
        changed=copy.deepcopy(self.definition)
        design_parameters.configure_design(self.definition,changed,basis)
        self.assertEqual(changed['design_policy']['explicit_trials'],{})
        step=next(s for s in changed['steps'] if s['id']=='spoke_locators')
        measurements=dict(up_to_date=1,draft_parameter_mismatches=0,middle_a_gap_mm=1,
                          middle_switch_gap_mm=0)
        self.assertEqual([r['measurement'] for r in checks.evaluate(step,measurements)
                          if not r['passed']],['middle_switch_gap_mm'])
        measurements['middle_switch_gap_mm']=0.02
        self.assertTrue(all(r['passed'] for r in checks.evaluate(step,measurements)))
        self.assertTrue(middle_search.meets_limits(limits,limits))
        self.assertFalse(middle_search.meets_limits(limits,{'A面':0.9}))
        self.assertFalse(middle_search.meets_limits({'A面':0.89,'开关包络':1},limits))
        record['review_history']=[{'feedback':'中间段到A面最小间距为1毫米'}]
        self.assertEqual(_trial_basis(record,self.definition)['middle_limits_mm'],{'A面':1,'开关包络':0.02})
        record['review_history'].append({'feedback':'优先增大中间段到A面的最小间距'})
        self.assertEqual(_trial_basis(record,self.definition)['middle_priority'],'A面')
        record['request']['task_id']='running'
        with self.assertRaises(flow.ParameterPolicyError):
            _trial_basis(record,self.definition)

    def test_middle_estimates_seed_trials_and_follow_the_current_basis(self):
        import copy
        from ai_cad.steering_wheel import design_parameters as dp
        from ai_cad.engineering_report import design_lines
        step = self.steps[19]
        key = self.steps[3]['output']
        basis = dict(reopened_verified=True,middle_height=dict(status='measured',height_mm=110))
        operands = dict(signed_seed=-190)
        record = dict(sha256='basis',measurements=basis,design_decision=dict(
            derived=dict(target='line_limits_mm',operands_mm=operands)))
        state = dict(flow=dict(self.definition,design_policy={'new_input':True}),
                     outputs={key:record},parameters={'baffle_thickness_mm':8.4},embedded_trials={})
        u,v = 'middle_position_u_mm','middle_position_v_mm'
        request = dp.missing_trial(state,step)
        self.assertEqual(request['parameter'],'middle_angle_deg')
        self.assertEqual(state['embedded_trials'],{})
        state['pending_parameter']=request
        dp.validate_embedded(state,{'middle_angle_deg':44.6})
        state['embedded_trials']['middle_angle_deg']=44.6
        params,decision = dp.prepare(step,copy.deepcopy(step['parameters']),state,{'source':{'sha256':'source'}})
        self.assertTrue(params['search_middle_position'])
        self.assertTrue(params['middle_supports'])
        self.assertTrue(all(p['body']=='辐条中间段' for p in params['middle_supports']))
        self.assertEqual(params['middle']['start_mm'],[-133,66])
        self.assertAlmostEqual(params['middle']['end_mm'][0],-115.19934885022508)
        self.assertEqual(decision['bindings'][u]['origin'],'estimated_trial')
        self.assertIn('自动试算',''.join(design_lines([decision])))
        self.assertNotIn(u,state['embedded_trials'])
        state['embedded_trials'][u]=130
        state['embedded_trials'][v]=64
        self.assertIsNone(dp.missing_trial(state,step))
        params,decision = dp.prepare(step,copy.deepcopy(step['parameters']),state,{'source':{'sha256':'source'}})
        self.assertNotIn('search_middle_position',params)
        self.assertEqual(params['middle']['start_mm'],[-130,64])
        self.assertEqual(decision['bindings'][u]['origin'],'explicit_trial')
        self.assertIn('133 mm',''.join(design_lines([decision])))
        record['sha256']='new'
        basis['middle_height']['height_mm']=120
        operands['signed_seed']=-200
        hints=dp.middle_estimates(state,step)
        self.assertEqual((hints[u]['estimate_mm'],hints[v]['estimate_mm'],hints[v]['basis_sha256']),(140,72,'new'))
        basis['middle_height']['status']='not_executed'
        self.assertEqual(list(dp.middle_estimates(state,step)),[u])
        state['embedded_trials'].clear()
        self.assertEqual(dp.missing_trial(state,step)['parameter'],v)
        operands['signed_seed']=200
        self.assertEqual(dp.missing_trial(state,step)['parameter'],u)
        self.assertFalse(dp.middle_estimates(state,step))
        operands['signed_seed']=-200
        basis['reopened_verified']=False
        self.assertFalse(dp.middle_estimates(state,step))
        state['outputs'].clear()
        self.assertFalse(dp.middle_estimates(state,step))

    def test_baffle_wall_pair_tracks_thickness_and_checks_reopened_formula(self):
        from ai_cad.steering_wheel import design_parameters, reference_spoke
        step = self.steps[19]
        raw = step['parameters']
        doc = Mock()
        for thickness in (8.4, 9.0):
            params, decision = design_parameters.prepare(step, raw,
                {'flow':self.definition,'parameters':{'baffle_thickness_mm':thickness}}, {'source':{'sha256':'upstream'}})
            self.assertNotIn('expected_thickness_mm', raw['baffle'])
            self.assertEqual(decision['derived']['value_mm'], [thickness/2]*2)
            doc.Part.Parameters.Item.return_value.Value = thickness
            walls = [SimpleNamespace(Value=thickness/2,OptionalRelation=SimpleNamespace(
                Name=f'AiCad_SpokeBaffleWall{i}')) for i in (1,2)]
            middle = [SimpleNamespace(Value=4.0)]*2
            with patch.object(reference_spoke,'_pad_walls',side_effect=[walls,middle]):
                self.assertEqual(reference_spoke.read_locator_walls(doc,params),
                                 {'baffle':[thickness/2]*2,'middle':[4,4]})
            from ai_cad.engineering_report import design_lines
            lines = list(design_lines([{**decision, 'wall_readback':{'baffle':[thickness/2]*2,'middle':[4,4]}}]))
            self.assertIn(f'{thickness/2:g}、{thickness/2:g} mm', lines[1])
            self.assertIn('中间段两侧壁厚重开读回 4、4 mm', lines[2])
            walls[1].OptionalRelation = None
            with patch.object(reference_spoke,'_pad_walls',return_value=walls), self.assertRaisesRegex(ValueError,'公式'):
                reference_spoke.read_locator_walls(doc,params)

    def test_baffle_thickness_rebuilds_neutral_profile_and_all_consumers(self):
        plan=flow.rebuild_plan(self.definition,{'baffle_thickness_mm'},[s['id'] for s in self.steps])
        self.assertEqual(plan['retained'],[s['id'] for s in self.steps[:16]])
        self.assertEqual(plan['execute'],[s['id'] for s in self.steps[16:]])
        for step in self.steps[16:18]:
            spec=flow.resolve(step['parameters'],{'baffle_thickness_mm':9.0,'draft_second_angle_deg':10})
            self.assertNotIn('plane_offset_mm',spec)
            self.assertEqual(spec['thickness_mm'],9.0)
            self.assertEqual(spec['bottom_reserved_thickness_mm'],3.0)
