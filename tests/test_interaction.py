import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ai_cad.application import Application, StaleRevision
from ai_cad.interaction import present, stage_result
from ai_cad.model_adapter import explain
from ai_cad.server import create_server
from clients.plugin_panel import guidance_for, guidance_text


def answer(**kwargs):
    return dict(action=kwargs['outcome']['actions'][0], explanation='已核对当前记录。', suggestion='请查看报告。')


class InteractionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Application(Path(tmp.name), {}, explainer=Mock(side_effect=answer))
        self.addCleanup(self.app.close)
        self.review = dict(task_id='a'*32, reports=[], state=dict(status='check_failed', revision=4,
            error='PRIVATE', outputs={'file':'PRIVATE'}, check=dict(step='solid', results=[
                dict(id='Q06.baffle_thickness', actual=9., minimum=8.4-1e-6, maximum=8.4+1e-6,
                     version='knowledge-tree-1124-V45', passed=False, source='PRIVATE')])))
        self.app.review = Mock(return_value=self.review)

    def test_read_only_http_stage_and_poll(self):
        server = create_server(self.app, 'x'*32)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        conn = dict(url=f'http://127.0.0.1:{server.server_port}', token='x'*32)
        before = json.dumps(self.review)
        self.assertIsNone(guidance_for(conn, {'receipt':dict(phase='running')}))
        self.app.explainer.assert_not_called()
        reply = guidance_for(conn, self.review)
        self.assertIn('请查看报告', guidance_text(reply))
        self.assertEqual(reply['outcome']['thickness']['target_mm'], 8.4)
        self.assertNotIn('PRIVATE', str(self.app.explainer.call_args))
        self.assertEqual(before, json.dumps(self.review))
        self.app.explainer.assert_called_once()

    def test_stale_or_client_supplied_facts(self):
        with self.assertRaises(ValueError):
            self.app.explain(dict(outcome=self.review))
        with self.assertRaises(StaleRevision):
            self.app.explain(dict(task_id='a'*32,revision=3))
        self.app.explainer.assert_not_called()
        def change(**kwargs):
            self.review['state']['revision'] += 1
            return answer(**kwargs)
        self.app.explainer.side_effect = change
        with self.assertRaises(StaleRevision):
            self.app.explain(dict(task_id='a'*32,revision=4))

    def test_invalid_guidance_does_not_change_result(self):
        facts = stage_result(self.review)
        for change in [dict(action='confirm'), dict(parameters={}), dict(suggestion='改为7.3毫米'),
                       dict(explanation='DS 已通过'), dict(explanation='')]:
            reply = present(facts, lambda **kw: {**answer(**kw), **change})
            self.assertEqual(reply, dict(source='fallback',outcome=facts))
        for model in (None, Mock(side_effect=TimeoutError)):
            self.assertEqual(present(facts, model)['source'], 'fallback')

    def test_receipt_and_input_projection(self):
        self.app.receipt = Mock(return_value=dict(phase='interrupted_unknown',error='PRIVATE'))
        reply = self.app.explain(dict(request_id='a'*32))
        self.assertEqual(reply['action'], 'verify_state')
        path = self.app.root/'PRIVATE.CATPart'
        path.write_bytes(b'PRIVATE')
        self.app.workflows['sample'] = dict(external_objects=dict(source=dict(sha256='x',objects={'A面':{}})))
        req = dict(workflow='sample', files=[str(path)])
        self.assertNotIn('guidance', self.app.select_inputs(req))
        facts = self.app.select_inputs(dict(req, explain=True))['guidance']['outcome']
        self.assertTrue(facts['needs_binding'])
        self.assertEqual(facts['missing_roles'], ['A面'])
        self.assertNotIn('PRIVATE',str(self.app.explainer.call_args_list))

    def test_recovery_actions(self):
        for kind, expected in [('stage_presentation','present'), ('report_export','republish'),
                               ('execution_recovery','reconcile')]:
            self.review.update(reports=[dict(kind=kind,available_command='reconcile')])
            self.review['state']['status'] = 'execution_error'
            self.assertIn(expected, stage_result(self.review)['actions'])

    def test_model_only_has_explanation_tool(self):
        with patch('ai_cad.model_adapter.urllib.request.build_opener') as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            fn = dict(name='propose_parameters',arguments='{}')
            response.read.return_value = json.dumps(dict(choices=[dict(message=dict(tool_calls=[dict(function=fn)]))]))
            with self.assertRaises(ValueError):
                explain(endpoint='http://localhost:9000', model='test',api_key='',skill='skill',
                        outcome=stage_result(self.review))
            body=json.loads(opener.return_value.open.call_args.args[0].data)
            self.assertEqual([t['function']['name'] for t in body['tools']],['explain_result'])
