"""真实回环HTTP模型/服务契约；CAD工序替身不冒充零件验收。"""
import json
import tempfile
import threading
import unittest
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from ai_cad import model_adapter
from ai_cad.application import Application
from ai_cad.server import create_server
from clients.model_cli import run_session
from clients.cli import call


class ModelServiceTests(unittest.TestCase):
    def test_user_change_after_completion_invalidates_confirmation_and_keeps_upstream(self):
        initial=run_session(self.connection,'sample',{},'fixture',self.skill,self.root/'first.json',
            lambda *args:{'decision':'propose','parameters':{'size':2},'reason':'initial'},
            auto_confirm_technical=True,timeout=3,poll_interval=.01)
        task=initial['task_id'];before=self.app.inspect(task)['state']
        contexts=[]
        def proposal(**context):
            contexts.append(context)
            return {'decision':'propose','parameters':{'size':3},'reason':'user requested change'}
        self.app.proposals.proposer=proposal
        identity=uuid.uuid4().hex
        request={'proposal_id':identity,'workflow':'sample','binding':{},'requirement':'change size to 3',
                 'task_id':task,'expected_revision':before['revision']}
        call(self.connection,'POST','/proposals',request)
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            record=call(self.connection,'GET','/proposals/'+identity)
            if record['status']!='generating':break
            time.sleep(.01)
        self.assertEqual(record['purpose'],'user_change')
        self.assertEqual(contexts[0]['state']['status'],'completed')
        self.assertEqual(contexts[0]['state']['proposal_purpose'],'user_change')
        call(self.connection,'POST','/proposal-reviews',{'proposal_id':identity,'decision':'accept','feedback':''})
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            receipt=self.app.receipt(identity)
            if receipt['phase'] not in {'accepted','running'}:break
            time.sleep(.01)
        self.assertEqual(receipt['phase'],'returned')
        after=self.app.inspect(task)['state']
        self.assertEqual(after['status'],'waiting_confirmation')
        self.assertEqual(after['parameters']['size'],3)
        self.assertEqual(after['outputs']['basis'],before['outputs']['basis'])
        self.assertEqual(after['recovery']['retained'],['upstream'])
        self.assertNotIn('sample',after['confirmations'])
        self.assertNotEqual(after['pending_confirmation']['fingerprint'],before['confirmations']['sample']['fingerprint'])
        self.assertTrue(any(e.get('event')=='confirmation_invalidated' for e in after['events']))
        self.assertEqual(self.executed,['upstream','sample','sample'])

    def test_user_change_requires_service_context_and_never_hides_technical_error(self):
        workflow=self.app.capabilities()['sample']
        proposal={'decision':'propose','parameters':{'size':3},'reason':'change'}
        state={'status':'waiting_confirmation','parameters':{'size':2},'attempts':[{'size':2}]}
        with self.assertRaises(ValueError):model_adapter.validate_proposal(proposal,workflow,state)
        self.assertEqual(model_adapter.validate_proposal(proposal,workflow,{**state,'proposal_purpose':'user_change'}),proposal)
        with self.assertRaises(ValueError):
            model_adapter.validate_proposal(proposal,workflow,{**state,'proposal_purpose':'user_change','status':'execution_error'})

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.definition = {'fixture_only': True, 'max_attempts': 3,
            'parameters': {'size': {'default': 1, 'unit': 'fixture', 'business_range_status': 'not_provided'}},
            'steps': [
                {'id': 'upstream', 'operation': 'datum', 'inputs': {}, 'output': 'basis', 'parameters': {}},
                {'id': 'sample', 'operation': 'datum', 'inputs': {'basis': 'basis'}, 'output': 'result',
                 'parameters': {'size': {'parameter': 'size'}}, 'requires_confirmation': True,
                 'checks': [{'id': 'size_check', 'measurement': 'size', 'minimum': 2, 'unit': 'fixture',
                             'version': '1', 'source': 'contract fixture, not CAD/DS'}]}]}
        self.app = Application(self.root / 'service', {'sample': self.definition},
            connector_factory=lambda binding: lambda: None, worker_context=lambda enter: None)
        self.addCleanup(self.app.close)
        self.server = create_server(self.app, 'local-service-token-' * 3)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.connection = {'url': 'http://127.0.0.1:' + str(self.server.server_port), 'token': 'local-service-token-' * 3}
        self.executed = []
        def execute(folder, step, parameters, inputs, path):
            self.executed.append(step['id'])
            path = path.with_suffix('.json')
            path.write_text(json.dumps(parameters), encoding='utf-8')
            return path, {'size': parameters.get('size', 0)}
        patcher = patch('ai_cad.steering_wheel.cad_execution.execute', side_effect=execute)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.skill = 'Return a fixture parameter proposal only.'

    def test_cli_cannot_execute_unrequested_trial(self):
        self.app.workflows['sample']['parameters']['baffle_thickness_mm']={
            'default':8.4,'unit':'mm','business_range_status':'not_provided'}
        with patch.object(self.app,'submit') as submit:
            result=run_session(self.connection,'sample',{},'自行加厚',self.skill,self.root/'trial.json',
                    lambda workflow,state:{'decision':'propose','parameters':{'baffle_thickness_mm':9},'reason':'trial'})
            self.assertEqual(result['status'],'model_stopped')
            submit.assert_not_called()

    def test_model_transport_service_recovery_and_authorized_confirmation(self):
        captured = []
        credentials = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                credentials.append(self.headers.get('Authorization'))
                captured.append(body)
                state = json.loads(body['messages'][1]['content'])['state']
                proposal = {'decision': 'propose', 'parameters': {'size': 2 if state else 1}, 'reason': 'fixture'}
                output = {'choices': [{'message': {'tool_calls': [{'function': {'name': 'propose_parameters',
                           'arguments': json.dumps(proposal)}}]}}]}
                payload = json.dumps(output).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
        model_server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=model_server.serve_forever, daemon=True).start()
        self.addCleanup(model_server.server_close)
        self.addCleanup(model_server.shutdown)
        def propose(workflow, state):
            return model_adapter.propose(endpoint='http://127.0.0.1:' + str(model_server.server_port), model='fixture',
                api_key='should-never-leave', skill=self.skill, requirement='Initial 1; after failure use 2', workflow=workflow, state=state)
        path = self.root / 'client.json'
        result = run_session(self.connection, 'sample', {'document': 'private-binding'}, 'fixture', self.skill,
            path, propose, auto_confirm_technical=True, timeout=3, poll_interval=.01)
        self.assertEqual(result['state']['status'], 'completed')
        self.assertEqual(self.executed, ['upstream', 'sample', 'sample'])
        self.assertEqual(len(captured), 2)
        self.assertEqual(credentials,[None,None])
        self.assertNotIn('private-binding', str(captured))
        self.assertNotIn(self.connection['token'], str(captured))
        failure = json.loads(captured[1]['messages'][1]['content'])['state']['check']['results'][0]
        self.assertEqual((failure['actual'], failure['minimum'], failure['passed']), (1, 2, False))
        state = self.app.inspect(result['task_id'])['state']
        self.assertEqual(state['recovery']['retained'], ['upstream'])
        self.assertEqual(state['confirmations']['sample']['confirmed_by'], 'user-authorized-automatic-technical-confirmation')
        again = run_session(self.connection, 'sample', {'document': 'private-binding'}, 'fixture', self.skill,
            path, lambda *args: self.fail('No model call after completion'), timeout=3)
        self.assertEqual(again['state']['run_id'], result['state']['run_id'])

    def test_waiting_confirmation_does_not_forge_authorization(self):
        result = run_session(self.connection, 'sample', {}, 'fixture', self.skill, self.root / 'client.json',
            lambda *args: {'decision': 'propose', 'parameters': {'size': 2}, 'reason': 'fixture'},
            timeout=3, poll_interval=.01)
        self.assertEqual(result['state']['status'], 'waiting_confirmation')
        self.assertEqual(self.app.inspect(result['task_id'])['state']['confirmations'], {})

    def test_timeout_then_resume_queries_same_request(self):
        entered, release = threading.Event(), threading.Event()
        def worker_context(entering):
            if entering:
                entered.set()
                if not release.wait(5):
                    raise TimeoutError('Test worker was not released')
        # 工序使用替身，不会获取COM连接；在真实串行worker入口建立可观察等待。
        self.app.worker_context = worker_context
        self.addCleanup(release.set)
        path = self.root / 'client.json'
        proposal = lambda *args: {'decision': 'propose', 'parameters': {'size': 2}, 'reason': 'fixture'}
        try:
            with self.assertRaises(TimeoutError):
                run_session(self.connection, 'sample', {}, 'fixture', self.skill, path, proposal,
                    timeout=.02, poll_interval=.01)
            self.assertTrue(entered.wait(2), 'Submitted request never entered the worker')
            request_id = json.loads(path.read_text())['pending_request']['request_id']
        finally:
            release.set()
        result = run_session(self.connection, 'sample', {}, 'fixture', self.skill, path,
            lambda *args: self.fail('Do not start twice'), timeout=3, poll_interval=.01)
        self.assertEqual(result['task_id'], request_id)
        self.assertEqual(len(list((self.root / 'service').glob('*/task.json'))), 1)

    def test_proposal_rejects_unknown_multi_change_and_wrong_dependency(self):
        workflow = self.app.capabilities()['sample']
        valid = {'decision': 'propose', 'parameters': {'size': 2}, 'reason': 'fixture'}
        model_adapter.validate_proposal(valid, workflow)
        for changes in [{'threshold': 0}, {'size': True}, {'size': float('nan')}]:
            with self.assertRaises(ValueError):
                model_adapter.validate_proposal({**valid, 'parameters': changes}, workflow)
        state = {'status': 'check_failed', 'check': {'step': 'upstream'}, 'parameters': {'size': 1}, 'attempts': [{'size': 1}]}
        with self.assertRaisesRegex(ValueError, 'does not affect'):
            model_adapter.validate_proposal(valid, workflow, state)
        state['check']['step'] = 'sample'
        with self.assertRaisesRegex(ValueError, 'already attempted'):
            model_adapter.validate_proposal({**valid, 'parameters': {'size': 1}}, workflow, state)
        with self.assertRaisesRegex(ValueError, 'one parameter'):
            model_adapter.validate_proposal({**valid, 'parameters': {}}, workflow, state)

    def test_cloud_requires_authorization_before_network(self):
        with self.assertRaisesRegex(ValueError, 'authorization'):
            model_adapter.propose(endpoint='https://example.invalid/v1', model='fixture', api_key='',
                skill=self.skill, requirement='fixture', workflow=self.app.capabilities()['sample'])


if __name__ == '__main__':
    unittest.main()
