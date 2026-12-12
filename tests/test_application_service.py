import copy
import hashlib
import json
from types import SimpleNamespace
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from unittest.mock import patch
from ai_cad.application import Application, BusyError, save
from ai_cad.server import create_server
from ai_cad import cad_session


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        first = json.loads((Path(__file__).parent / "fixtures/steering_baffle_flow.json").read_text())["steps"][0]
        self.definition = {"steps": [first], "parameters": {}, "max_attempts": 3}
        self.application = Application(self.temp.name, {"basis": self.definition},
            connector_factory=lambda binding: lambda: object(), worker_context=lambda enter: None)
        self.addCleanup(self.application.close)

    def request(self):
        return {"request_id": uuid.uuid4().hex, "command": "start",
                "workflow": "basis", "binding": {}, "parameters": {}}

    def test_reconcile_command_retains_candidate_until_explicit_retry(self):
        from ai_cad.steering_wheel import runtime
        original=runtime.cad_execution.execute
        def fail_after_output(*args):
            original(*args)
            raise RuntimeError('fixture response failed')
        request=self.request()
        with patch.object(runtime.cad_execution,'execute',side_effect=fail_after_output):
            self.application.submit(request);self.wait(request['request_id'])
        snapshot=self.application.inspect(request['request_id']);state=snapshot['state']
        folder=Path(snapshot['runtime_root'])/state['run_id']
        candidate=folder/(state['executions'][-1]['output_stem']+'.json')
        content=candidate.read_bytes()
        reconciliation={'request_id':uuid.uuid4().hex,'command':'reconcile',
                        'task_id':request['request_id'],'expected_revision':state['revision']}
        with patch.object(runtime.cad_execution,'execute') as execute:
            self.application.submit(reconciliation)
            receipt=self.wait(reconciliation['request_id'])
            self.assertEqual(receipt['phase'],'returned')
            execute.assert_not_called()
        self.assertEqual(self.application.submit(reconciliation),receipt)
        state=self.application.inspect(request['request_id'])['state']
        self.assertEqual(state['status'],'execution_error')
        self.assertEqual(state['outputs'],{})
        self.assertEqual(len(state['attempts']),1)
        retry={'request_id':uuid.uuid4().hex,'command':'retry',
               'task_id':request['request_id'],'expected_revision':state['revision']}
        self.application.submit(retry);self.wait(retry['request_id'])
        self.assertEqual(self.application.inspect(request['request_id'])['state']['status'],'completed')
        self.assertEqual(candidate.read_bytes(),content)

    def test_technical_failure_report_reaches_existing_report_entry_and_stage_index(self):
        from clients.plugin_panel import report_text
        request=self.request()
        with patch('ai_cad.application.runtime.cad_execution.execute',side_effect=RuntimeError('fixture failure')):
            self.application.submit(request)
            self.wait(request['request_id'])
        snapshot=self.application.inspect(request['request_id']);state=snapshot['state']
        reports=self.application.reports(request['request_id'])
        recovery=next(r for r in reports if r.get('kind')=='execution_recovery')
        self.assertEqual(recovery['revision'],state['revision'])
        self.assertTrue(recovery['reconciliation_required'])
        folder=Path(snapshot['runtime_root'])/state['run_id']
        artifact=json.loads((folder/'execution-recovery.json').read_text(encoding='utf-8'))
        self.assertEqual(artifact,recovery)
        stage=json.loads((folder/'stages/stage-01/index.json').read_text(encoding='utf-8'))
        self.assertEqual(stage['execution_recovery']['sha256'],hashlib.sha256((folder/'execution-recovery.json').read_bytes()).hexdigest())
        rendered=report_text(reports)
        self.assertIn('执行结果核对',rendered)
        self.assertIn('不解除重试限制',rendered)
        self.assertEqual(self.application.inspect(request['request_id'])['state'],state)

    def test_report_lock_republish_retains_gate_and_never_replays_cad(self):
        from ai_cad import stage_artifacts
        from ai_cad.steering_wheel import runtime
        from clients.plugin_panel import action_states, recovery_action, report_text
        definition = self.application.workflows['basis']
        definition['steps'][0]['requires_confirmation'] = True
        definition['engineering_checks'] = ['Q06']
        original = stage_artifacts.replace_metadata
        def locked(temporary, path):
            if path.suffix == '.xlsx':
                with temporary.open('rb'):
                    original(temporary, path)
            else:
                original(temporary, path)
        request = self.request()
        task_id = request['request_id']
        def republish():
            return dict(request_id=uuid.uuid4().hex,command='republish',task_id=task_id,
                        expected_revision=state['revision'])
        with patch.object(stage_artifacts, 'replace_metadata', locked):
            self.application.submit(request)
            receipt = self.wait(task_id)
            self.assertEqual(receipt['phase'],'returned')
            self.assertEqual(receipt['report_export']['status'],'write_failed')
            review = self.application.review(task_id)
            state = review['state']
            folder = Path(review['runtime_root'])/state['run_id']
            before = (folder/'state.json').read_bytes()
            self.assertEqual(state['status'],'waiting_confirmation')
            self.assertEqual(recovery_action(state,review['reports']),'republish')
            self.assertIn('xlsx',report_text(review['reports']))
            self.assertEqual(action_states('ai',review,reports=review['reports']),
                             {'start':False,'continue':True,'change':False})
            self.assertFalse(any(action_states('demo',review,pending=True,reports=review['reports']).values()))
            self.application.connector_factory = unittest.mock.Mock(side_effect=AssertionError('Unexpected connection'))
            retry = republish()
            self.application.submit(retry)
            self.assertEqual(self.wait(retry['request_id'])['report_export']['status'],'write_failed')
        self.application.close()
        self.application = Application(self.temp.name,{'basis':definition},
            connector_factory=unittest.mock.Mock(side_effect=AssertionError('Unexpected connection')))
        self.addCleanup(self.application.close)
        self.assertEqual(recovery_action(state,self.application.reports(task_id)),'republish')
        with patch.object(runtime.cad_execution,'execute') as execute:
            command = republish()
            self.application.submit(command)
            receipt = self.wait(command['request_id'])
            self.assertEqual(receipt['report_export']['status'],'published')
            self.assertEqual(self.application.submit(command),receipt)
            with self.assertRaisesRegex(ValueError,'No pending'):
                self.application.submit(republish())
            execute.assert_not_called()
        self.application.connector_factory.assert_not_called()
        self.assertEqual((folder/'state.json').read_bytes(),before)
        self.assertTrue((folder/f"engineering-checks-r{state['revision']}.xlsx").is_file())
        self.application.close()
        self.application = Application(self.temp.name,{'basis':definition})
        self.addCleanup(self.application.close)
        self.assertIsNone(recovery_action(state,self.application.reports(task_id)))
        self.assertFalse(any(r.get('kind')=='report_export' for r in self.application.reports(task_id)))

    def test_report_integrity_error_is_not_an_export_lock(self):
        request = self.request()
        with patch('ai_cad.stage_artifacts.write_index',side_effect=ValueError('Stage asset missing or changed')):
            self.application.submit(request)
            receipt = self.wait(request['request_id'])
        self.assertEqual(receipt['phase'],'rejected_or_failed')
        self.assertNotIn('report_export',receipt)

    def test_engineering_gaps_reach_client_reports_and_stage_index(self):
        definition=copy.deepcopy(self.definition)
        definition['engineering_checks']=['Q01','Q02','Q03','Q04','Q05','Q06','Q07','Q08']
        self.application.workflows['basis']=definition
        request=self.request();self.application.submit(request)
        self.assertEqual(self.wait(request['request_id'])['phase'],'returned')
        snapshot=self.application.inspect(request['request_id'])
        state=snapshot['state']
        self.assertEqual(state['status'],'completed')  # 纯计算夹具完成不提升DS状态。
        report=next(r for r in self.application.reports(request['request_id']) if r.get('kind')=='engineering_checks')
        self.assertEqual(report['not_implemented'],6)
        self.assertEqual(report['partial'],0)
        self.assertEqual(report['not_executed'],2)
        self.assertEqual(report['revision'],state['revision'])
        folder=Path(snapshot['runtime_root'])/state['run_id']
        stage=json.loads((folder/'stages/stage-01/index.json').read_text(encoding='utf-8'))
        self.assertEqual(stage['engineering_report'],report)
        html=folder/'engineering-checks.html'
        self.assertEqual(stage['engineering_html']['sha256'],hashlib.sha256(html.read_bytes()).hexdigest())
        self.assertEqual(stage['engineering_html']['file'],'../../engineering-checks.html')
        self.assertIn('Q06.baffle_thickness',html.read_text(encoding='utf-8'))
        self.assertIn('state.json',html.read_text(encoding='utf-8'))

    def wait(self, identity):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            receipt = self.application.receipt(identity)
            if receipt["phase"] not in {"accepted", "running"}:
                return receipt
            time.sleep(.01)
        self.fail("Worker did not return")

    def test_http_authentication_and_idempotent_real_request(self):
        server = create_server(self.application, "x" * 32)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = "http://127.0.0.1:" + str(server.server_port)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with self.assertRaises(urllib.error.HTTPError) as error:
            opener.open(url + "/capabilities")
        self.assertEqual(error.exception.code, 401)
        request = self.request()
        def send(payload):
            req = urllib.request.Request(url + "/commands", data=json.dumps(payload).encode(),
                headers={"Authorization": "Bearer " + "x" * 32}, method="POST")
            with opener.open(req, timeout=5) as response:
                return json.load(response)
        first = send(request)
        self.assertEqual(first["task_id"], request["request_id"])
        self.assertEqual(self.wait(first["request_id"])["phase"], "returned")
        state = self.application.inspect(first["task_id"])["state"]
        self.assertEqual(state["status"], "completed")
        send(request)
        self.assertEqual(self.application.inspect(first["task_id"])["state"]["run_id"], state["run_id"])
        self.assertEqual(len(list(Path(self.temp.name).glob("*/runtime/*/state.json"))), 1)
        changed = copy.deepcopy(request)
        changed["binding"] = {"different": True}
        with self.assertRaises(urllib.error.HTTPError) as error:
            send(changed)
        self.assertEqual(error.exception.code, 400)

    def test_selected_output_is_used_for_execution_and_all_readers(self):
        output=Path(self.temp.name)/'用户 输出';output.mkdir()
        request=self.request();request['output_directory']=str(output)
        self.application.submit(request)
        self.assertEqual(self.wait(request['request_id'])['phase'],'returned')
        snapshot=self.application.inspect(request['request_id'])
        folder=output/('ai-cad-'+request['request_id'])
        self.assertEqual(snapshot['runtime_root'],str(folder))
        self.assertTrue((folder/snapshot['state']['run_id']/'state.json').is_file())
        self.assertFalse((Path(self.temp.name)/request['request_id']/'runtime').exists())
        self.assertEqual(self.application.model_context(request['request_id'])['state']['status'],'completed')
        self.application.reports(request['request_id'])
        self.application.close()
        restarted=Application(self.temp.name,{'basis':self.definition},
            connector_factory=lambda binding:lambda: object(),worker_context=lambda enter:None)
        try:self.assertEqual(restarted.inspect(request['request_id']),snapshot)
        finally:restarted.close()

    def test_selected_input_preserves_registered_identity_and_is_task_local(self):
        asset=Path(self.temp.name)/'用户 输入.CATPart';asset.write_bytes(b'known asset')
        spec={'path':'D:/old/asset.CATPart','sha256':hashlib.sha256(asset.read_bytes()).hexdigest(),
              'objects':{'A':[{'collection':'HybridBodies','name':'A'}]},'unit':'mm','coordinate_system':'design_global'}
        self.application.workflows['basis']['external_objects']={'source':spec}
        self.assertEqual(self.application.capabilities()['basis']['required_inputs'],['source'])
        request=self.request();request['input_paths']={'source':str(asset)}
        with patch('ai_cad.application.runtime.start'):
            self.application.submit(request);self.wait(request['request_id'])
        task=json.loads((Path(self.temp.name)/request['request_id']/'task.json').read_text(encoding='utf-8'))
        expected=copy.deepcopy(spec);expected['path']=str(asset)
        self.assertEqual(task['definition']['external_objects']['source'],expected)
        self.assertEqual(self.application.workflows['basis']['external_objects']['source'],spec)
        self.assertNotIn('runtime_root',self.application.model_context(request['request_id']))
        asset.write_bytes(b'changed asset')
        request=self.request();request['input_paths']={'source':str(asset)}
        with self.assertRaisesRegex(ValueError,'SHA256'):self.application.submit(request)
        self.assertFalse((Path(self.temp.name)/request['request_id']).exists())

    def test_existing_output_subfolder_is_never_overwritten(self):
        output=Path(self.temp.name)/'output';output.mkdir()
        request=self.request();request['output_directory']=str(output)
        occupied=output/('ai-cad-'+request['request_id']);occupied.mkdir()
        preserved=occupied/'user.txt';preserved.write_text('keep')
        with self.assertRaises(FileExistsError):self.application.submit(request)
        self.assertEqual(preserved.read_text(),'keep')
        self.assertFalse((Path(self.temp.name)/request['request_id']).exists())

    def test_default_output_is_adjacent_to_explicit_primary_input(self):
        asset=Path(self.temp.name)/'设计输入.CATPart';asset.write_bytes(b'fixture')
        spec={'path':str(asset),'sha256':hashlib.sha256(asset.read_bytes()).hexdigest()}
        self.application.workflows['basis']['external_objects']={'A':spec,'column':copy.deepcopy(spec)}
        request=self.request()
        with self.assertRaisesRegex(ValueError,'primary input'):self.application.submit(request)
        request['primary_input']='A'
        with patch('ai_cad.application.runtime.start'):
            self.application.submit(request);self.wait(request['request_id'])
        expected=asset.parent/'AI_CAD_Output'/('ai-cad-'+request['request_id'])
        self.assertEqual(self.application.inspect(request['request_id'])['runtime_root'],str(expected))
        self.assertTrue(expected.is_dir())
        self.assertEqual(asset.read_bytes(),b'fixture')

    def test_shutdown_refuses_active_work_then_closes_both_submission_paths(self):
        self.application.active='cad-request'
        with self.assertRaises(BusyError):self.application.request_shutdown()
        self.assertFalse(self.application.closed)
        self.application.active=None
        self.application.proposals.active='model-request'
        with self.assertRaises(BusyError):self.application.request_shutdown()
        self.assertFalse(self.application.proposals.closed)
        self.application.proposals.active=None
        self.assertEqual(self.application.request_shutdown(),{'status':'stopping'})
        self.assertTrue(self.application.closed)
        self.assertTrue(self.application.proposals.closed)
        with self.assertRaisesRegex(ValueError,'closing'):self.application.submit(self.request())

    def test_authenticated_http_shutdown_exits_server_loop(self):
        from clients.cli import call
        server=create_server(self.application,'shutdown-test-'*3)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        connection={'url':'http://127.0.0.1:'+str(server.server_port),'token':'shutdown-test-'*3}
        self.assertEqual(call(connection,'POST','/shutdown',{}),{'status':'stopping'})
        thread.join(timeout=2)
        self.assertFalse(thread.is_alive())

    def test_worker_busy_and_binding_failure_precedes_runtime(self):
        entered, release = threading.Event(), threading.Event()
        def acquire():
            entered.set()
            release.wait(3)
            raise ValueError("wrong host")
        self.application.connector_factory = lambda binding: acquire
        self.addCleanup(release.set)
        request = self.request()
        self.application.submit(request)
        self.assertTrue(entered.wait(2))
        with self.assertRaises(BusyError):
            self.application.submit(self.request())
        release.set()
        self.assertEqual(self.wait(request["request_id"])["phase"], "rejected_or_failed")
        self.assertIsNone(self.application.inspect(request["request_id"])["state"])

    def test_final_measurement_report_keeps_latest_cad_result_presented(self):
        self.application.workflows['basis']['steps'].append({
            'id':'distance','operation':'clearance','inputs':{'first':'basis','second':'basis'},
            'output':'distance_report','parameters':{}})
        def execute(folder,step,parameters,inputs,path):
            path=path.with_suffix('.CATPart' if step['id']=='datum' else '.json')
            path.write_bytes(b'fixture only')
            return path,{}
        with patch('ai_cad.application.runtime.cad_execution.execute',side_effect=execute), patch(
                'ai_cad.application.runtime.cad_execution.present',return_value={'shown':True}) as present:
            request=self.request();self.application.submit(request)
            receipt=self.wait(request['request_id'])
            self.assertEqual(receipt['phase'],'returned')
            present.assert_called_once()
            self.assertEqual(present.call_args.args[0].suffix,'.CATPart')
            state=self.application.inspect(request['request_id'])['state']
            self.assertEqual(state['completed'],['datum','distance'])
            self.assertEqual(state['ds_status'],'not_evaluated')

    def test_display_retry_cannot_switch_files_or_hide_saved_changes(self):
        from ai_cad.application import _present_stage
        from ai_cad.steering_wheel import runtime
        folder = Path(self.temp.name)
        part = folder/'result.CATPart'
        part.write_bytes(b'original')
        record = dict(file=part.name, sha256=runtime.digest(part))
        state = dict(run_id='test', revision=4, status='completed', completed=['one'],
                     outputs={'part':record},flow={'steps':[{'id':'one','output':'part'}]})
        with patch.object(runtime.cad_execution,'present') as show:
            with self.assertRaisesRegex(ValueError,'no longer matches'):
                _present_stage(folder, state, {}, previous=dict(record,file='other.CATPart'))
            show.assert_not_called()
            def modified(path):
                path.write_bytes(b'changed')
                raise RuntimeError('view failed')
            show.side_effect=modified
            with self.assertRaisesRegex(ValueError,'changed saved asset'):
                _present_stage(folder, state, {}, previous=record)

    def test_failed_display_keeps_original_confirmation_and_reopens_without_build(self):
        from ai_cad.steering_wheel import runtime
        from clients.plugin_panel import TaskClient, action_states, recovery_action, stage_notice, report_text
        definition = self.application.workflows['basis']
        definition['steps'][0]['requires_confirmation'] = True
        def generate(folder, step, parameters, inputs, path):
            part = path.with_suffix('.CATPart')
            part.write_bytes(b'test-only')
            return part, {}
        server = create_server(self.application, 'x'*32)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        conn = {'url':f'http://127.0.0.1:{server.server_port}', 'token':'x'*32}
        journal = Path(self.temp.name)/'panel.json'
        with patch.object(runtime.cad_execution,'execute',side_effect=generate) as build, patch.object(
                runtime.cad_execution,'present',side_effect=[RuntimeError('duplicate ID'),
                                                            {'up_to_date':False},{'up_to_date':True}]) as display:
            client = TaskClient(conn, {}, journal)
            client.submit('start', workflow='basis', parameters={})
            task = client.record['task_id']
            self.assertEqual(self.wait(task)['phase'], 'returned')
            client = TaskClient(conn, {}, journal)
            view = client.refresh()
            state = view['state']
            folder = Path(view['runtime_root']) / state['run_id']
            before = (folder/'state.json').read_bytes()
            self.assertEqual(state['status'], 'waiting_confirmation')
            self.assertIn('duplicate ID', report_text(view['reports']))
            self.assertIn('重新展示零件', stage_notice('ai', state, view['reports']))
            self.assertEqual(action_states('ai', view, reports=view['reports']),
                             {'start':False, 'continue':True, 'change':False})
            with self.assertRaisesRegex(ValueError,'presented'):
                self.application.submit(dict(request_id=uuid.uuid4().hex, task_id=task,command='confirm',
                    expected_revision=state['revision'],fingerprint=state['pending_confirmation']['fingerprint'],
                    confirmed_by='test'))
            for _ in range(2):
                self.assertEqual(recovery_action(state,view['reports']), 'present')
                client.submit('present',expected_revision=state['revision'])
                self.assertEqual(self.wait(client.record['request_id'])['phase'],'returned')
                client = TaskClient(conn, {}, journal)
                view = client.refresh()
                self.assertEqual((folder/'state.json').read_bytes(),before)
            self.assertIsNone(recovery_action(state,view['reports']))
            self.assertTrue(view['receipt']['presentation']['up_to_date'])
            self.assertEqual(len({c.args[0] for c in display.call_args_list}),1)
            build.assert_called_once()
            self.assertEqual(display.call_count,3)
        self.application.close()
        self.application = Application(self.temp.name,{'basis':definition})
        self.addCleanup(self.application.close)
        self.assertIsNone(recovery_action(state,self.application.reports(task)))
        with self.assertRaisesRegex(ValueError,'No pending presentation'):
            self.application.submit(dict(request_id=uuid.uuid4().hex,task_id=task,command='present',
                                         expected_revision=state['revision']))

    def test_panel_reviews_four_gates_over_http_and_rechecks_files(self):
        from clients.plugin_panel import TaskClient
        definition = self.application.workflows['basis']
        first = definition['steps'][0]
        definition['steps'] = [dict(copy.deepcopy(first), id=f'gate{i}', output=f'part{i}',
                                    requires_confirmation=True) for i in range(4)]
        definition['engineering_checks'] = ['Q01']
        server = create_server(self.application, 'x'*32)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        conn = {'url':f'http://127.0.0.1:{server.server_port}', 'token':'x'*32}
        journal = Path(self.temp.name)/'panel.json'
        client = TaskClient(conn, {}, journal)
        client.submit('start', workflow='basis', parameters={})
        for i in range(4):
            self.assertEqual(self.wait(client.record['request_id'])['phase'], 'returned')
            client = TaskClient(conn, {}, journal)
            with patch.object(self.application,'inspect',wraps=self.application.inspect) as read_state:
                view = client.refresh()
                self.assertEqual(read_state.call_count, 1)
            state = view['state']
            self.assertEqual(state['pending_confirmation']['step'], f'gate{i}')
            self.assertEqual(len(state['completed']), i+1)
            self.assertEqual(view['reports'][-1]['revision'], state['revision'])
            self.assertEqual(view['reports'][-2]['step']['id'], f'gate{i}')
            path = Path(view['runtime_root'])/state['run_id']/state['pending_confirmation']['report']
            saved = path.read_bytes()
            path.write_bytes(saved+b' ')
            with self.assertRaisesRegex(ValueError,'Report asset changed'):
                self.application.review(view['task_id'])
            path.write_bytes(saved)
            self.assertEqual(client.refresh()['state']['revision'], state['revision'])
            if i == 0:
                other = TaskClient(conn, {}, Path(self.temp.name)/'second.json')
                other.record = dict(client.record)
                other.snapshot = client.snapshot
            client.confirm('offline-test')
            if i == 0:
                self.assertEqual(self.wait(client.record['request_id'])['phase'], 'returned')
                self.assertEqual(other.confirm('late')['phase'], 'stale_revision')
                self.assertIsNone(other.snapshot)
                self.assertTrue(other.record['pending'])
                reopened = TaskClient(conn, {}, other.journal)
                latest = reopened.refresh()['state']
                self.assertEqual(latest['pending_confirmation']['step'], 'gate1')
                self.assertEqual(len(latest['confirmations']), 1)
                self.assertEqual(latest['confirmations']['gate0']['confirmed_by'], 'offline-test')
        self.assertEqual(self.wait(client.record['request_id'])['phase'], 'returned')
        final = client.refresh()['state']
        self.assertEqual(final['status'], 'completed')
        self.assertEqual(len(final['confirmations']), 4)
        self.assertEqual(len(final['attempts']), 1)

    def test_registered_freeze_is_enforced_on_direct_commands_and_model_context(self):
        definition = self.application.workflows['basis']
        definition['parameters'] = {'height':{'default':0,'freeze':{'at':'default','source':'test only'}}}
        definition['steps'][0]['parameters']['bottom_point'][2] = {'parameter':'height'}
        request = self.request()
        request['parameters'] = {'height':1}
        with self.assertRaisesRegex(ValueError,'冻结'):
            self.application.submit(request)
        self.assertFalse((self.application.root/request['request_id']).exists())
        request['parameters'] = {}
        self.application.submit(request)
        self.assertEqual(self.wait(request['request_id'])['phase'],'returned')
        state = self.application.model_context(request['request_id'])['state']
        self.assertEqual(state['decision_context']['adjustable_parameters'],{})
        self.assertNotIn('propose_single_parameter_change',state['decision_context']['allowed_actions'])
        command = {'request_id':uuid.uuid4().hex, 'task_id':request['request_id'],'command':'resume',
                   'expected_revision':state['revision'],'parameter_changes':{'height':1}}
        with self.assertRaisesRegex(ValueError,'冻结'):
            self.application.submit(command)
        self.assertFalse((self.application.root/command['request_id']).exists())

    def test_duplicate_resume_is_rejected_before_worker_and_receipt(self):
        definition=self.application.workflows['basis']
        definition['parameters']={'height':{'default':0}}
        definition['steps'][0]['parameters']['bottom_point'][2]={'parameter':'height'}
        request=self.request()
        self.application.submit(request)
        self.assertEqual(self.wait(request['request_id'])['phase'],'returned')
        state=self.application.inspect(request['request_id'])['state']
        command={'command':'resume','task_id':request['request_id'],'request_id':uuid.uuid4().hex,
                 'expected_revision':state['revision'],'parameter_changes':{'height':0}}
        with patch.object(self.application.pool,'submit') as schedule:
            with self.assertRaisesRegex(ValueError,'already attempted'):
                self.application.submit(command)
            schedule.assert_not_called()
        self.assertFalse((self.application.root/command['request_id']).exists())
        self.assertEqual(state,self.application.inspect(request['request_id'])['state'])

    def test_confirmation_and_stale_revision(self):
        self.application.workflows["basis"]["steps"][0]["requires_confirmation"] = True
        request = self.request()
        self.application.submit(request)
        self.wait(request["request_id"])
        state = self.application.inspect(request["request_id"])["state"]
        self.assertEqual(state["status"], "waiting_confirmation")
        command = {"request_id": uuid.uuid4().hex, "command": "confirm", "task_id": request["request_id"],
                   "expected_revision": state["revision"] - 1,
                   "fingerprint": state["pending_confirmation"]["fingerprint"], "confirmed_by": "test-user"}
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.application.submit(command)
        command["expected_revision"] = state["revision"]
        self.application.submit(command)
        self.wait(command["request_id"])
        self.assertEqual(self.application.inspect(request["request_id"])["state"]["status"], "completed")
        reports = self.application.reports(request["request_id"])
        self.assertEqual([r['step']['id'] for r in reports], ['datum'])
        self.assertEqual(reports[0]['run_id'],state['run_id'])

    def test_restart_never_replays_unknown_operation(self):
        self.application.close()
        request = self.request()
        directory = Path(self.temp.name) / request['request_id']
        directory.mkdir()
        save(directory / 'task.json', {'workflow': 'basis', 'binding': {},
                                      'definition': self.definition})
        save(directory / 'receipt.json', {'phase': 'running',
             'task_id': directory.name, 'request_id': directory.name, 'request': request})
        with patch('ai_cad.application.runtime.start') as start, patch(
                'ai_cad.application.runtime.resume') as resume:
            restarted = Application(self.temp.name, {'basis': self.definition},
                connector_factory=lambda binding: lambda: None, worker_context=lambda enter: None)
            try:
                receipt = restarted.receipt(directory.name)
                self.assertEqual(receipt['phase'], 'interrupted_unknown')
                self.assertEqual(restarted.submit(request), receipt)
                baseline = {str(p.relative_to(self.temp.name)): p.read_bytes()
                            for p in Path(self.temp.name).rglob('*') if p.is_file()}
                for command in ('resume', 'confirm', 'retry', 'retry_inputs', 'reconcile'):
                    followup = {'request_id': uuid.uuid4().hex, 'command': command,
                                'task_id': directory.name, 'expected_revision': 0}
                    if command == 'resume':
                        followup['parameter_changes'] = {'size': 2}
                    elif command == 'confirm':
                        followup.update(fingerprint='unknown', confirmed_by='test-user')
                    with self.subTest(command=command):
                        with self.assertRaisesRegex(ValueError, 'requires reconciliation'):
                            restarted.submit(followup)
                self.assertEqual(baseline, {str(p.relative_to(self.temp.name)): p.read_bytes()
                                 for p in Path(self.temp.name).rglob('*') if p.is_file()})
                self.assertIsNone(restarted.active)
                start.assert_not_called()
                resume.assert_not_called()
            finally:
                restarted.close()

    def test_real_binding_contract_rejects_wrong_or_ambiguous_host(self):
        class Documents:
            Count = 1
            def Item(self, index):
                return SimpleNamespace(FullName=str(Path(self_temp) / "bound.CATPart"))
        self_temp = self.temp.name
        app = SimpleNamespace(Caption="CATIA V5", FullName="D:/catia/CNEXT.exe", Documents=Documents())
        binding = {"pid": 123, "document": str(Path(self.temp.name) / "bound.CATPart")}
        connector = cad_session.bound_connector(binding)
        with patch("win32com.client.GetActiveObject", return_value=app):
            with patch.object(cad_session, "application_processes", return_value=[123]):
                self.assertIs(connector(), app)
            for candidates in ([456], [123, 456], []):
                with patch.object(cad_session, "application_processes", return_value=candidates):
                    with self.assertRaisesRegex(ValueError, "process"):
                        connector()
            app.Documents.Count = 0
            with patch.object(cad_session, "application_processes", return_value=[123]):
                with self.assertRaisesRegex(ValueError, "document"):
                    connector()
            # 即使路径相同，匹配多个文档也不能任取一个。
            app.Documents.Count = 2
            with patch.object(cad_session, "application_processes", return_value=[123]):
                with self.assertRaisesRegex(ValueError, "ambiguous"):
                    connector()

    def test_new_design_binds_empty_standard_host_without_document(self):
        app = SimpleNamespace(Caption="CATIA V5", FullName="D:/catia/CNEXT.exe")
        connector = cad_session.bound_connector({"pid": 123})
        with patch("win32com.client.GetActiveObject", return_value=app):
            with patch.object(cad_session, "application_processes", return_value=[123]):
                self.assertIs(connector(), app)
            for candidates in ([456], [123, 456], []):
                with patch.object(cad_session, "application_processes", return_value=candidates):
                    with self.assertRaisesRegex(ValueError, "process"):
                        connector()
            app.Caption = "CATIA V5 for Student"
            with self.assertRaisesRegex(ValueError, "standard CATIA V5"):
                connector()

    def test_changed_code_requires_service_restart(self):
        with patch("ai_cad.application.runtime.execution_signature", return_value="changed"):
            with self.assertRaisesRegex(ValueError, "restart service"):
                self.application.submit(self.request())
        self.assertEqual(list(Path(self.temp.name).glob("*/receipt.json")), [])

    def test_cad_session_context_is_released(self):
        bound = SimpleNamespace(Caption="CATIA V5")
        legacy = SimpleNamespace(Caption="CATIA V5")
        with cad_session.session(lambda: bound):
            self.assertIs(cad_session.connect(), bound)
        with patch("win32com.client.GetActiveObject", return_value=legacy) as lookup:
            self.assertIs(cad_session.connect(), legacy)
            lookup.assert_called_once()

    def test_nonstandard_session_rejected_before_document_or_process_lookup(self):
        binding = {"pid":123,"document":str(Path(self.temp.name)/"bound.CATPart")}
        for caption in ("CATIA V5 用于学生", "CATIA V5 for Student", "CATIA V5 DEMONSTRATION", "CATIA V6", ""):
            app = SimpleNamespace(Caption=caption)
            with self.subTest(caption=caption), patch("win32com.client.GetActiveObject", return_value=app):
                with self.assertRaisesRegex(ValueError, "standard CATIA V5"):
                    cad_session.connect()
                with self.assertRaisesRegex(ValueError, "standard CATIA V5"):
                    cad_session.bound_connector(binding)()

    def test_failed_inner_session_restores_outer_task_binding(self):
        outer = SimpleNamespace(Caption="CATIA V5")
        inner = SimpleNamespace(Caption="CATIA V5")
        with cad_session.session(lambda: outer):
            with self.assertRaisesRegex(RuntimeError, "CAD operation failed"):
                with cad_session.session(lambda: inner):
                    self.assertIs(cad_session.connect(), inner)
                    raise RuntimeError("CAD operation failed")
            self.assertIs(cad_session.connect(), outer)
        fallback = SimpleNamespace(Caption="CATIA V5")
        with patch("win32com.client.GetActiveObject", return_value=fallback):
            self.assertIs(cad_session.connect(), fallback)


if __name__ == "__main__":
    unittest.main()
