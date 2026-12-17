"""服务持有提案与审阅；替身模型不构成Qwen或CAD验收。"""
import copy
import json
import tempfile
import time
import unittest
import uuid
import threading
from pathlib import Path
from unittest.mock import Mock
from ai_cad.application import Application
from ai_cad.server import create_server
from clients.plugin_panel import TaskClient


class ProposalTests(unittest.TestCase):
    def test_invalid_selected_input_is_rejected_before_model_request(self):
        from ai_cad.steering_wheel import runtime
        source=Path(self.temp.name)/'registered.CATPart';source.write_bytes(b'registered fixture')
        other=Path(self.temp.name)/'different.CATPart';other.write_bytes(b'different fixture')
        self.app.workflows['sample']['external_objects']={'design':{'path':str(source),'sha256':runtime.digest(source)}}
        request=self.request();request['input_paths']={'design':str(other)}
        with self.assertRaisesRegex(ValueError,'registered SHA256'):
            self.app.proposals.create(request)
        self.model.assert_not_called()
        self.assertIsNone(self.app.proposals.active)
        moved=Path(self.temp.name)/'moved.CATPart';moved.write_bytes(source.read_bytes())
        request['input_paths']={'design':str(moved)}
        self.assertEqual(self.ready(request)['status'],'ready')
        self.assertEqual(self.app.workflows['sample']['external_objects']['design']['path'],str(source))
        self.assertNotIn(str(moved),str(self.model.call_args))

    def test_panel_client_http_rejection_reproposal_acceptance_and_task_query(self):
        server=create_server(self.app,'proposal-test-token-'*3)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        connection={'url':'http://127.0.0.1:'+str(server.server_port),'token':'proposal-test-token-'*3}
        client=TaskClient(connection,{},Path(self.temp.name)/'client/journal.json')
        def wait_proposal():
            until=time.monotonic()+3
            while time.monotonic()<until:
                result=client.refresh_proposal()['proposal']
                if result['status']!='generating':return result
                time.sleep(.01)
            self.fail('HTTP proposal did not return')
        client.propose(workflow='sample',requirement='size=2',input_paths={})
        self.assertEqual(wait_proposal()['status'],'ready')
        client.review_proposal('reject','size=3 please')
        self.model.return_value={'decision':'propose','parameters':{'size':3},'reason':'feedback'}
        client.repropose();self.assertEqual(wait_proposal()['status'],'ready')
        result=client.review_proposal('accept','')
        self.assertEqual(result['proposal']['status'],'accepted')
        until=time.monotonic()+3
        while time.monotonic()<until:
            result=client.refresh()
            if result.get('state'):break
            time.sleep(.01)
        self.assertEqual(result['state']['parameters']['size'],3)
        self.assertEqual(result['state']['status'],'completed')
        restored=TaskClient(connection,{},client.journal)
        self.assertEqual(restored.refresh_proposal()['proposal']['status'],'accepted')
        self.model.return_value={'decision':'propose','parameters':{'size':2},'reason':'new'}
        task_id=client.record['task_id']
        client.propose(workflow='sample',requirement='size=2',task_id=task_id,
                       expected_revision=result['state']['revision'])
        proposal=wait_proposal()
        self.assertEqual(proposal['proposal']['decision'],'propose')
        from ai_cad.application import StaleRevision
        self.app.submit=Mock(side_effect=StaleRevision('Stale revision'))
        self.assertEqual(client.review_proposal('accept','')['proposal']['status'],'stale_revision')
        self.assertEqual(client.refresh()['state']['parameters']['size'],3)
        self.assertFalse((self.app.root/proposal['id']/'receipt.json').exists())
        self.assertEqual(TaskClient(connection,{},client.journal).refresh_proposal()['proposal']['status'],'stale_revision')
        self.app.submit.assert_called_once()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        step=json.loads((Path(__file__).parent/'fixtures/steering_baffle_flow.json').read_text())['steps'][0]
        self.workflow={'steps':[step],'parameters':{'size':{'default':1}},'max_attempts':3}
        self.model=Mock(return_value={'decision':'propose','parameters':{'size':2},'reason':'fixture'})
        self.app=Application(self.temp.name,{'sample':self.workflow},proposer=self.model,
                             connector_factory=lambda binding:lambda:object(),worker_context=lambda entering:None)
        self.addCleanup(self.app.close)
    def request(self):
        return {'proposal_id':uuid.uuid4().hex,'workflow':'sample','requirement':'fixture requirement',
                'binding':{'pid':123,'document':'D:/input.CATPart'}}
    def ready(self, request):
        self.app.proposals.create(request)
        until=time.monotonic()+3
        while time.monotonic()<until:
            record=self.app.proposals.inspect(request['proposal_id'])
            if record['status']!='generating':return record
            time.sleep(.01)
        self.fail('Proposal did not return')
    def test_contact_preview_keeps_separation_failure_visible(self):
        from ai_cad.steering_wheel import wheel_search as ws, design_parameters as dp, runtime
        from ai_cad.engineering_report import review_lines
        definition=runtime.read(Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
        for wheel,middle,expected in [({}, {},'wheel_preview_available'),({'开关包络':.2},{},'wheel_feasible'),({}, {'A面':.2},'wheel_feasible')]:
            prepared=copy.deepcopy(definition)
            dp.configure_design(definition,prepared,dict(wheel_limits_mm=wheel,middle_limits_mm=middle))
            self.assertEqual(prepared['steps'][19]['checks'][-1]['measurement'],expected)
        limits={'开关包络':1e-5,'A面':1e-5}
        obs=dict(volume_mm3=20,A面=.15,开关包络=0)
        item=dict(bridge_supports='verified',wheel=obs)
        self.assertIsNone(ws.select([item],limits))
        self.assertIs(ws.contact_candidate([item],limits),item)
        with self.assertRaises(ValueError): ws.verify(obs,obs,limits)
        ws.verify(obs,obs,limits,contact_preview=True)
        with self.assertRaises(ValueError): ws.verify(dict(obs,A面=0),obs,limits,contact_preview=True)
        review=dict(version='test',status='completed',steps=[dict(step='locators',file='test',measurements=dict(
            middle_search=dict(contact_preview=True,selected=item)))],issues=[],instructions=[],changes=[])
        self.assertIn('未通过技术分离检查',''.join(review_lines(review)))

    def test_contact_retry_uses_current_wall_and_reports_attempts(self):
        from ai_cad.steering_wheel.middle_search import contact_offsets
        from ai_cad.engineering_report import design_lines
        anchor=dict(u_mm=10,v_mm=12,A面=2)
        spec=dict(angle_deg=0,wall_1_mm=4,length_mm=25)
        choices=list(contact_offsets(anchor,spec))
        self.assertEqual(choices[:4],[(10,11),(10,13),(9,11),(9,13)])
        self.assertLessEqual(len(choices),30)
        search=dict(status='limits_not_met',applied=False,trials=[],contact_retry=dict(anchor_mm=[10,12],attempts=3))
        self.assertIn('联合试算 3 次',''.join(design_lines([dict(middle_search=search)])))

    def test_whole_fill_registered_files_and_rewording(self):
        from ai_cad.steering_wheel import runtime
        from ai_cad.parameter_intent import whole_fill_request
        from ai_cad.engineering_report import design_lines
        definition=runtime.read(Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
        self.app.workflows['sample']=definition
        paths={}
        for name,asset in definition['external_objects'].items():
            path=Path(self.temp.name)/(name+'.CATPart')
            path.write_bytes(name.encode())
            asset['sha256']=runtime.digest(path)
            paths[name]=str(path)
        self.model.return_value=dict(decision='stop',parameters={},reason='未指定间距')
        req=dict(self.request(),requirement='构建尽可能填充的方向盘',input_paths=paths)
        first=self.ready(req)
        self.assertEqual(first['proposal']['decision'],'propose')
        self.assertEqual(first['trial_basis']['wheel_limits_mm'],{})
        self.app.proposals.review(dict(proposal_id=first['id'],decision='reject',feedback='构建整轮骨架尽可能填满的方向盘'))
        second=self.ready(dict(req,proposal_id=uuid.uuid4().hex,previous_proposal=first['id']))
        self.assertEqual(second['trial_basis'],first['trial_basis'])
        self.model.assert_not_called()
        for text in ('不要尽可能填满的方向盘','整轮骨架尽可能填满，辐板厚度9毫米','尽可能填满'):
            self.assertFalse(whole_fill_request(text))
        lines=''.join(design_lines([dict(wheel_limits_mm={})]))
        self.assertEqual(lines.count('0.00001 mm'),2)

    def test_proposal_stops_on_frozen_default_or_unapproved_value(self):
        from ai_cad.model_adapter import workflow_context
        spec = self.app.workflows['sample']['parameters']['size']
        spec.update(unit='mm',business_range_status='approved',
                    business_range={'min':1,'max':3,'source':'private source'},
                    freeze={'at':'default','source':'private source'})
        context = workflow_context(self.app.capabilities()['sample'])
        self.assertNotIn('private source',str(context))
        self.assertEqual(context['parameters']['size']['freeze_at'],'default')
        self.assertEqual(context['parameters']['size']['business_range'],{'min':1,'max':3})
        self.app.submit=Mock()
        for reason in ('冻结','交集'):
            record = self.ready(self.request())
            self.assertEqual(record['proposal']['decision'],'stop')
            self.assertIn(reason,record['proposal']['reason'])
            with self.assertRaisesRegex(ValueError,'Stop proposal'):
                self.app.proposals.review({'proposal_id':record['id'],'decision':'accept','feedback':''})
            spec.pop('freeze',None)
            self.model.return_value['parameters']['size']=4
        self.app.submit.assert_not_called()

    def customer_request(self):
        from ai_cad.steering_wheel import runtime
        definition=json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_basis_flow.json').read_text(encoding='utf-8'))
        self.app.workflows['sample']=definition
        asset=Path(self.temp.name)/'customer.CATPart';asset.write_bytes(b'customer geometry fixture')
        request=self.request()
        request['design_inputs']={'sources':{'customer':{'path':str(asset),'sha256':runtime.digest(asset),'unit':'mm','coordinate_system':'design_global'}},
             'bindings':{role:{'source':'customer','object_path':[{'collection':'HybridShapes','name':role}]} for role in definition['input_roles']}}
        self.model.return_value={'decision':'propose','parameters':{},'reason':'customer fixture'}
        return request,asset

    def test_changed_customer_source_rejected_before_execution_submission(self):
        request,asset=self.customer_request();record=self.ready(request)
        self.assertEqual(record['status'],'ready')
        asset.write_bytes(b'changed after proposal')
        self.app.submit=Mock()
        with self.assertRaisesRegex(ValueError,'version changed'):
            self.app.proposals.review({'proposal_id':record['id'],'decision':'accept','feedback':''})
        self.app.submit.assert_not_called()
        self.assertEqual(self.app.proposals.inspect(record['id'])['status'],'ready')

    def test_customer_snapshot_forwarded_without_exposing_paths_to_model(self):
        request,asset=self.customer_request();record=self.ready(request)
        frozen=copy.deepcopy(record['input_snapshot'])
        request['design_inputs']['bindings']['A面']['object_path'][0]['name']='caller mutation'
        self.assertNotIn(str(asset),str(self.model.call_args))
        self.app.submit=Mock(return_value={'phase':'accepted','task_id':record['id']})
        self.app.proposals.review({'proposal_id':record['id'],'decision':'accept','feedback':''})
        sent=self.app.submit.call_args.args[0]['design_inputs']
        self.assertEqual(sent,{k:frozen[k] for k in ('sources','bindings')})
        self.assertNotIn('required_roles',sent)

    def test_new_design_proposal_pauses_before_parameter_use_and_resumes_same_task(self):
        from unittest.mock import patch
        from ai_cad.steering_wheel import runtime
        request,asset=self.customer_request()
        definition=json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        definition['steps']=definition['steps'][:3]
        # 只测提案到单值补录，虚拟步骤没有 9 点选边，不承担真实极值计算。
        definition['steps'][2]['operation']='datum'
        for step in definition['steps']:
            step.pop('checks',None)
            step['engineering_rules']=[]
            step['requires_confirmation']=False
        definition['engineering_checks']=['Q02']
        self.app.workflows['sample']=definition
        request['design_inputs']['bindings']={role:{'source':'customer','object_path':[{'collection':'HybridShapes','name':role}]} for role in definition['input_roles']}
        def load(folder,state):
            path=folder/'loaded.CATPart'
            path.write_bytes(asset.read_bytes())
            state['outputs']['customer_input_0']={'file':path.name,'sha256':runtime.digest(path)}
            return True
        def simulate(folder,step,parameters,inputs,path):
            path.write_text(step['id'])
            return path,{}
        def wait(job):
            until=time.monotonic()+5
            while time.monotonic()<until and self.app.active is not None:
                time.sleep(.01)
            receipt=self.app.receipt(job)
            self.assertEqual(receipt['phase'],'returned',receipt.get('error'))
            return self.app.inspect(receipt['task_id'])['state']
        with patch.object(runtime,'load_inputs',load),patch.object(runtime.cad_execution,'execute',side_effect=simulate) as cad,patch('ai_cad.application._present_stage'):
            record=self.ready(request)
            self.assertEqual(record['status'],'ready',record.get('error'))
            self.app.proposals.review({'proposal_id':record['id'],'decision':'accept','feedback':''})
            state=wait(record['id'])
            self.assertEqual(state['status'],'waiting_parameter',state.get('error'))
            self.assertEqual(cad.call_count,2)
            job=uuid.uuid4().hex
            self.app.submit(dict(command='resume',task_id=record['id'],expected_revision=state['revision'],
                                 request_id=job,parameter_changes={'reference_offset_mm':310}))
            final=wait(job)
            self.assertEqual(final['run_id'],state['run_id'])
            self.assertEqual(final['status'],'completed',final.get('error'))
            self.assertEqual(cad.call_count,3)
            self.assertEqual(cad.call_args.args[2]['offset_mm'],310)
            self.assertEqual(final['parameter_sources']['reference_offset_mm'],'explicit_trial')
            self.assertEqual(final['attempts'][0]['reference_offset_mm'],300)
            from ai_cad.steering_wheel import flow
            self.assertEqual(flow.effective_attempts(final)[0]['reference_offset_mm'],310)
            with self.assertRaisesRegex(ValueError,'already attempted'):
                runtime.plan_resume(final,{'reference_offset_mm':310})

    def test_confirmed_guide_selection_survives_model_proposal_and_acceptance(self):
        request, asset = self.customer_request()
        definition = json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        self.app.workflows['sample'] = definition
        request['design_inputs']['bindings'] = {role: {'source': 'customer',
            'object_path': [{'collection': 'HybridShapes', 'name': role}]} for role in definition['input_roles']}
        selection = {name: [{'length_mm': 10+i, 'samples_mm': [i,0,10-20*i,i,0,5-20*i,i,0,-20*i]}]
                     for i, name in enumerate(('twelve', 'nine', 'six'))}
        request['design_inputs']['guide_selections'] = copy.deepcopy(selection)
        sections = copy.deepcopy(next(s for s in definition['steps'] if s['operation']=='section_sources')['parameters']['curves'])
        request['design_inputs']['section_selections'] = copy.deepcopy(sections)
        spokes = {name: {'edges': [
            {'length_mm':10+i,'samples_mm':[i,0,0,i,5,0,i,10,0]} for i in (1,2)],
            'anchor_endpoints':[{'edge':0,'endpoint':0},{'edge':1,'endpoint':1}]}
            for name in ('middle','baffle')}
        request['design_inputs']['spoke_selections'] = copy.deepcopy(spokes)
        review = {k:{'method':'manual','pool':100,'choices':[]}
                  for k in ('middle','baffle','sections','twelve','nine','six')}
        review['baffle'].update(method='accepted',choices=[[1,6],[2,7]])
        request['design_inputs']['selection_review'] = copy.deepcopy(review)
        for key in ('guide_selections','section_selections','spoke_selections'):
            incomplete=copy.deepcopy(request)
            del incomplete['design_inputs'][key]
            with self.assertRaisesRegex(ValueError,'选区'):
                self.app.proposals.create(incomplete)
            with self.assertRaisesRegex(ValueError,'选区'):
                self.app.submit(dict(command='start',request_id=uuid.uuid4().hex,parameters={},
                                     workflow='sample',binding={},design_inputs=incomplete['design_inputs']))
            self.model.assert_not_called()
        record = self.ready(request)
        self.assertEqual(record['status'], 'ready')
        request['design_inputs']['guide_selections']['nine'] = []
        request['design_inputs']['section_selections'] = {}
        request['design_inputs']['spoke_selections'] = {}
        request['design_inputs']['selection_review'] = {}
        self.assertNotIn('selection_review', str(self.model.call_args))
        self.assertNotIn('samples_mm', str(self.model.call_args))
        self.app.submit = Mock(return_value={'phase': 'accepted', 'task_id': record['id']})
        self.app.proposals.review({'proposal_id': record['id'], 'decision': 'accept', 'feedback': ''})
        self.assertEqual(self.app.submit.call_args.args[0]['design_inputs']['guide_selections'], selection)
        self.assertEqual(self.app.submit.call_args.args[0]['design_inputs']['section_selections'], sections)
        self.assertEqual(self.app.submit.call_args.args[0]['design_inputs']['spoke_selections'], spokes)
        self.assertEqual(self.app.submit.call_args.args[0]['design_inputs']['selection_review'], review)

    def test_customer_input_cannot_mix_sample_override(self):
        request,asset=self.customer_request();request['input_paths']={}
        with self.assertRaisesRegex(ValueError,'cannot mix'):self.app.proposals.create(request)
        self.model.assert_not_called()

    def test_reject_feedback_reproposal_and_accept_use_stored_parameters(self):
        request=self.request();record=self.ready(request)
        self.assertEqual(record['status'],'ready')
        self.assertEqual(list(Path(self.temp.name).glob('*/task.json')),[])
        review={'proposal_id':request['proposal_id'],'decision':'reject','feedback':'改成3'}
        self.app.proposals.review(review)
        self.assertEqual(self.app.proposals.review(review)['status'],'rejected')
        next_request={**request,'proposal_id':uuid.uuid4().hex,'previous_proposal':request['proposal_id']}
        self.model.return_value={'decision':'propose','parameters':{'size':3},'reason':'follow feedback'}
        revised=self.ready(next_request)
        self.assertEqual(self.model.call_args.kwargs['reviews'][0]['feedback'],'改成3')
        self.assertNotIn('binding',self.model.call_args.kwargs)
        self.app.submit=Mock(return_value={'phase':'accepted','task_id':revised['id'],'request_id':revised['id']})
        accepted={'proposal_id':revised['id'],'decision':'accept','feedback':''}
        self.app.proposals.review(accepted);self.app.proposals.review(accepted)
        self.assertEqual(self.app.submit.call_count,1)
        self.assertEqual(self.app.submit.call_args.args[0]['parameters'],{'size':3})
        self.assertEqual(self.app.proposals.inspect(request['proposal_id'])['status'],'rejected')
    def test_empty_rejection_and_changed_workflow_cannot_execute(self):
        request=self.request();self.ready(request)
        with self.assertRaises(ValueError):
            self.app.proposals.review({'proposal_id':request['proposal_id'],'decision':'reject','feedback':''})
        self.app.workflows['sample']['parameters']['size']['default']=9
        with self.assertRaisesRegex(ValueError,'changed'):
            self.app.proposals.review({'proposal_id':request['proposal_id'],'decision':'accept','feedback':''})
    def test_reproposal_cannot_silently_change_input_context(self):
        request=self.request();self.ready(request)
        self.app.proposals.review({'proposal_id':request['proposal_id'],'decision':'reject','feedback':'retry'})
        request={**request,'proposal_id':uuid.uuid4().hex,'previous_proposal':request['proposal_id'],
                 'output_directory':'D:/different'}
        with self.assertRaisesRegex(ValueError,'retain'):self.app.proposals.create(request)
    def test_relative_intent_uses_measurement_and_rechecks_before_accept(self):
        from ai_cad.steering_wheel import checks, runtime
        definition = runtime.read(Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
        self.app.workflows['sample'] = definition
        step = next(s for s in definition['steps'] if s['id']=='baffle_solid')
        rule = next(r for r in checks.rules_for(step) if r['id']=='Q06.baffle_thickness')
        failed = dict(rule,actual=9.,passed=False)
        key = 'baffle_thickness_mm'
        state = dict(status='check_failed',revision=7,check=dict(step=step['id'],results=[failed]),
                     parameters={key:9.},attempts=[{key:9.}])
        task = uuid.uuid4().hex
        folder = self.app.root/task
        folder.mkdir()
        (folder/'task.json').write_text(json.dumps(dict(binding=self.request()['binding'],workflow='sample')))
        self.app.model_context = Mock(return_value={'state':state})
        self.app.submit = Mock(return_value={'task_id':task})
        def ask(text, direction='thin_baffle'):
            self.model.return_value = dict(decision=direction,parameters={},reason='语义方向')
            return self.ready(dict(self.request(),task_id=task,expected_revision=7,requirement=text))
        def accept(row):
            self.app.proposals.review(dict(proposal_id=row['id'],decision='accept',feedback=''))
        for text in ('不要把辐板改薄','辐板减薄0.2毫米','把轮圈做薄一点'):
            self.assertEqual(ask(text)['proposal']['decision'],'stop')
        self.assertEqual(ask('辐板加厚一点','thicken_baffle')['proposal']['decision'],'stop')
        row = ask('辐板太厚了，薄一点')
        self.assertEqual(row['proposal']['parameters'],{key:8.4})
        failed['actual']=8.4
        with self.assertRaises(ValueError):
            accept(row)
        self.app.submit.assert_not_called()
        failed['actual']=9.
        accept(ask('请把辐板稍微做薄些'))
        self.assertEqual(self.app.submit.call_args.args[0]['parameter_changes'],{key:8.4})
        state['status']='completed'
        state['engineering_checks'] = dict(results=[dict(rule_results=[dict(id='Q06.baffle_thickness',
            source_cells='V45',actual_mm=8.4,target_mm=8.4,status='passed')])])
        row = ask('辐板太厚了，薄一点')
        self.assertEqual(row['proposal']['decision'],'stop')
        self.app.inspect = Mock(return_value={'state':state})
        self.app.explainer = Mock(return_value=dict(action='clarify', explanation='实测8.4毫米，已满足样件目标。',
                                                    suggestion='请确认规格或指定试验值。'))
        info = self.app.explain(dict(proposal_id=row['id']))
        self.assertEqual(info['outcome']['code'], 'sample_target_reached')
        self.assertEqual(info['source'], 'model')
        self.assertNotIn('requirement', str(self.app.explainer.call_args))
        self.app.submit.assert_called_once()

    def test_rule_recovery_requires_unique_target_and_current_revision(self):
        from ai_cad.steering_wheel import checks,runtime
        definition=runtime.read(Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
        self.app.workflows['sample']=definition
        step=next(s for s in definition['steps'] if s['id']=='baffle_solid')
        rule=next(r for r in checks.rules_for(step) if r['id']=='Q06.baffle_thickness')
        failed={**rule,'actual':9.0,'passed':False}
        state={'status':'check_failed','revision':7,'check':{'step':step['id'],'results':[failed]},
               'parameters':{'baffle_thickness_mm':9.0},'attempts':[{'baffle_thickness_mm':9.0}]}
        task_id=uuid.uuid4().hex
        folder=self.app.root/task_id
        folder.mkdir()
        (folder/'task.json').write_text(json.dumps({'binding':self.request()['binding'],'workflow':'sample'}))
        self.app.model_context=Mock(return_value={'state':state})
        self.app.submit=Mock(return_value={'task_id':task_id})
        def request():
            return dict(self.request(),task_id=task_id,expected_revision=7,rule_recovery=True)
        def offered():
            from unittest.mock import patch
            snapshot = dict(workflow='sample', runtime_root=self.temp.name,
                            state=dict(state, run_id='fixture', events=[]))
            with patch.object(self.app, 'inspect', return_value=snapshot):
                return any(r['kind']=='rule_recovery' for r in self.app.review(task_id)['reports'])
        self.assertTrue(offered())
        spec = definition['parameters']['baffle_thickness_mm']
        spec['freeze'] = {'at':'start','source':'test rule'}
        self.assertFalse(offered())
        self.assertEqual(self.ready(request())['proposal']['decision'],'stop')
        self.model.assert_not_called()
        del spec['freeze']
        state['check']['results'].append(dict(failed,id='other'))
        self.assertEqual(self.ready(request())['proposal']['decision'],'stop')
        state['check']['results'].pop()
        state['attempts'].append({'baffle_thickness_mm':8.4})
        self.assertFalse(offered())
        self.assertEqual(self.ready(request())['proposal']['decision'],'stop')
        self.model.assert_not_called()
        state['attempts'].pop()
        self.model.return_value={'decision':'propose','parameters':{'baffle_thickness_mm':8.6},'reason':'unsupported'}
        self.assertEqual(self.ready(request())['proposal']['decision'],'stop')
        self.model.return_value={'decision':'propose','parameters':{'baffle_thickness_mm':8.4},'reason':'fixed rule'}
        approved=self.ready(request())
        self.assertEqual(approved['purpose'],'rule_recovery')
        state['revision']=8
        with self.assertRaisesRegex(ValueError,'Stale'):
            self.app.proposals.review({'proposal_id':approved['id'],'decision':'accept','feedback':''})
        self.app.submit.assert_not_called()
        self.assertEqual(self.app.proposals.inspect(approved['id'])['status'],'stale_revision')

    def test_structure_request_cannot_be_silently_converted_to_dimensions(self):
        from ai_cad.steering_wheel import runtime
        definition=runtime.read(Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
        self.app.workflows['sample']=definition
        self.model.return_value={'decision':'propose','parameters':{},'reason':'default'}
        self.app.submit=Mock()
        for text,key in [('在６点钟方向增加一根辐条','six_oclock_spoke'),('改成三辐式','alternative_layout'),
                         ('不要取消下辐条','six_oclock_spoke'),
                         ('该平台不允许镜像','independent_sides'),('禁止使用左右镜像','independent_sides'),
                         ('左右辐条独立设计','independent_sides'),('需要非对称骨架','independent_sides'),
                         ('生成时钟弹簧安装孔','clock_spring_mount'),('补底罩固定柱','cover_mount'),
                         ('按平台选择 Hub','hub_interface')]:
            with self.subTest(text=text):
                request={**self.request(),'requirement':text}
                record=self.ready(request)
                self.assertEqual(record['proposal']['decision'],'stop')
                self.assertEqual(record['unsupported_features'],[key])
                with self.assertRaisesRegex(ValueError,'Stop proposal'):
                    self.app.proposals.review({'proposal_id':record['id'],'decision':'accept','feedback':''})
        self.app.submit.assert_not_called()
        self.model.assert_not_called()
        for feedback,decision in [('厚度按默认值','stop'),('改用样件结构','propose')]:
            self.app.proposals.review({'proposal_id':record['id'],'decision':'reject','feedback':feedback})
            request={**request,'proposal_id':uuid.uuid4().hex,'previous_proposal':record['id']}
            record=self.ready(request)
            self.assertEqual(record['proposal']['decision'],decision)
        self.model.assert_called_once()
        self.app.submit.assert_not_called()

    def test_rim_section_is_not_a_lower_spoke_and_scope_has_no_paths(self):
        from ai_cad.model_adapter import workflow_context
        from ai_cad.steering_wheel import runtime
        from ai_cad.proposal_service import structure_conflicts
        definition=runtime.read(Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
        definition['scope_gaps'][0]['next_action']='private local path'
        self.app.workflows['sample']=definition
        context=workflow_context(self.app.capabilities()['sample'])
        self.assertIn('six_oclock_spoke',[gap.get('feature') for gap in context['scope_gaps']])
        self.assertNotIn('private local path',str(context))
        self.assertNotIn('external_objects',str(context))
        for text in ['只调整6点轮圈截面宽度','使用3/9点双辐条，不增加六点辐条','测量开关包络间距']:
            self.assertEqual(structure_conflicts(definition,text,[]),[])
        pending=structure_conflicts(definition,'生成HUB和6点辐条',[{'feedback':'取消HUB'}])
        self.assertEqual([gap['feature'] for gap in pending],['six_oclock_spoke'])

    def test_trial_requires_user_value_on_current_parameter_not_model_reason(self):
        from ai_cad.steering_wheel import runtime
        self.app.workflows['sample']=runtime.read(Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
        self.app.submit=Mock()
        for text,changes in [('把辐板厚度调大一点',{'baffle_thickness_mm':9}),
                             ('轮圈9点位置',{'baffle_thickness_mm':9}),
                             ('辐板厚度为9毫米',{'section9_width_mm':9}),
                             ('辐板厚度为9毫米',{}),
                             ('辐板厚度为9毫米',{'baffle_thickness_mm':9,'guide_extension_mm':6}),
                             ('不要把辐板厚度改为9毫米',{'baffle_thickness_mm':9}),
                             ('辐板厚度为9毫米，辐板厚度为10毫米',{'baffle_thickness_mm':9}),
                             ('辐板厚度为9厘米',{'baffle_thickness_mm':9}),
                             ('辐板厚度为9至10毫米',{'baffle_thickness_mm':9}),
                             ('辐板厚度增加9毫米',{'baffle_thickness_mm':9})]:
            with self.subTest(text=text,changes=changes):
                self.model.return_value={'decision':'propose','parameters':changes,'reason':'辐板厚度为9毫米'}
                record=self.ready({**self.request(),'requirement':text})
                self.assertEqual(record['proposal']['decision'],'stop')
                self.assertIn('试验值',record['proposal']['reason'])
                with self.assertRaisesRegex(ValueError,'Stop proposal'):
                    self.app.proposals.review({'proposal_id':record['id'],'decision':'accept','feedback':''})
        self.app.submit.assert_not_called()

    def test_explicit_trial_can_be_revised_without_reusing_rejected_number(self):
        from ai_cad.steering_wheel import runtime
        self.app.workflows['sample']=runtime.read(Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
        self.model.return_value={'decision':'propose','parameters':{'baffle_thickness_mm':9},'reason':'trial'}
        request={**self.request(),'requirement':'使用已绑定的输入构建骨架，首次辐板厚度必须为9.0毫米，其他参数沿用默认。'}
        record=self.ready(request)
        self.assertEqual(record['trial_basis']['baffle_thickness_mm']['value'],9)
        for feedback,decision in [('加厚一点','stop'),('辐板厚度为 9.0 mm','propose')]:
            self.app.proposals.review({'proposal_id':record['id'],'decision':'reject','feedback':feedback})
            request={**request,'proposal_id':uuid.uuid4().hex,'previous_proposal':record['id']}
            record=self.ready(request)
            self.assertEqual(record['proposal']['decision'],decision)
        self.app.submit=Mock(return_value={'phase':'accepted','task_id':record['id']})
        self.app.proposals.review({'proposal_id':record['id'],'decision':'accept','feedback':''})
        self.assertEqual(self.app.submit.call_args.args[0]['parameters'],{'baffle_thickness_mm':9})

    def test_trial_labels_cover_registered_flows_and_reset_requires_instruction(self):
        from ai_cad.parameter_intent import trial_basis, ParameterPolicyError
        from ai_cad.steering_wheel import runtime, flow
        from ai_cad.model_adapter import workflow_context
        units={'mm':'毫米','deg':'度','ratio':''}
        for path in (Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows').glob('reference*.json'):
            workflow=runtime.read(path)
            public=workflow_context(flow.describe(workflow))
            for name,spec in workflow['parameters'].items():
                label=public['parameters'][name]['trial_names'][0]
                value=spec['default']
                proposal={'decision':'propose','parameters':{name:value}}
                self.assertEqual(trial_basis(workflow,proposal,'按默认值',initial=True),{})
                with self.assertRaises(ParameterPolicyError):
                    trial_basis(workflow,proposal,'根据模型建议修改',initial=False)
                text=label+'改为'+str(value)+units[spec['unit']]
                self.assertIn(name,trial_basis(workflow,proposal,text,initial=False))
                self.assertIn(name,trial_basis(workflow,proposal,label+'恢复默认值',initial=False))

    def test_invalid_width_stops_before_execution_submission(self):
        from ai_cad.steering_wheel import runtime
        self.app.workflows['sample']=runtime.read(Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
        self.model.return_value={'decision':'propose','parameters':{'section12_width_mm':0},'reason':'invalid'}
        self.app.submit=Mock()
        record=self.ready(self.request())
        self.assertEqual(record['proposal']['decision'],'stop')
        self.assertIn('section12_profile', record['proposal']['reason'])
        self.app.submit.assert_not_called()

    def test_submission_error_is_not_automatically_replayed(self):
        request=self.request();self.ready(request)
        self.app.submit=Mock(side_effect=TimeoutError)
        review={'proposal_id':request['proposal_id'],'decision':'accept','feedback':''}
        with self.assertRaises(TimeoutError):self.app.proposals.review(review)
        with self.assertRaisesRegex(ValueError,'not ready'):self.app.proposals.review(review)
        self.assertEqual(self.app.submit.call_count,1)
        self.assertEqual(self.app.proposals.inspect(request['proposal_id'])['execution_request']['request_id'],request['proposal_id'])


if __name__=='__main__':unittest.main()
