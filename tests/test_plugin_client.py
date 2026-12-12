import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from clients.plugin_panel import TaskClient


class PluginClientTests(unittest.TestCase):
    def test_reopen_after_recovery_queries_latest_receipt_instead_of_accepted_proposal(self):
        with tempfile.TemporaryDirectory() as folder:
            journal=Path(folder)/'client.json'
            client=TaskClient({}, {'pid':123}, journal)
            client.record={'task_id':'t'}
            client.proposal_record={'request':{'proposal_id':'old','binding':client.binding}}
            client._save_proposal()
            for action in ('reconcile','retry'):
                with patch('clients.plugin_panel.call',side_effect=TimeoutError):
                    with self.assertRaises(TimeoutError):client.submit(action,expected_revision=7)
                identity=client.record['request_id']
                client=TaskClient({},client.binding,journal)
                self.assertIsNone(client.proposal_record)
                with patch('clients.plugin_panel.call',side_effect=[dict(phase='returned',task_id='t',request_id=identity),{'task_id':'t','reports':[],'state':{'status':'execution_error'}}]) as transport:
                    client.refresh()
                    self.assertEqual(transport.call_args_list[0].args[1:],('GET','/receipts/'+identity))
            with patch('clients.plugin_panel.call',return_value={'status':'generating'}):
                client.propose(workflow='sample',requirement='new')
            self.assertEqual(TaskClient({},client.binding,journal).proposal_record,client.proposal_record)

    def test_mode_survives_direct_stage_confirmation_and_receipt_must_match(self):
        with tempfile.TemporaryDirectory() as folder:
            journal = Path(folder)/'client.json'
            client = TaskClient({}, {'pid':123}, journal)
            with patch('clients.plugin_panel.call',return_value={'phase':'accepted'}):
                client.submit('start',workflow='reference_generated_armature',parameters={})
                client.record['pending'] = False
                client.submit('confirm',expected_revision=52)
            restored = TaskClient({},client.binding,journal)
            self.assertEqual(restored.record['panel_mode'],'demo')
            correct = dict(phase='returned',task_id=restored.record['task_id'],request_id=restored.record['request_id'])
            for receipt in (dict(correct,task_id='other'),dict(correct,request_id='other'),dict(phase='returned')):
                with patch('clients.plugin_panel.call',return_value=receipt) as transport:
                    with self.assertRaisesRegex(ValueError,'回执'):
                        restored.refresh()
                    self.assertEqual(transport.call_count,1)
                    self.assertTrue(restored.record['pending'])

    def test_uncertain_post_is_journaled_and_never_replayed(self):
        with tempfile.TemporaryDirectory() as folder:
            journal=Path(folder)/'client.json'
            client=TaskClient({}, {'pid':123,'document':'D:/owned.CATPart'}, journal)
            with patch('clients.plugin_panel.call',side_effect=TimeoutError) as transport:
                with self.assertRaises(TimeoutError):client.submit('start',workflow='reference_baffle',parameters={})
                request=json.loads(journal.read_text())['request']
                self.assertEqual(request['binding'],client.binding)
                with self.assertRaisesRegex(ValueError,'unknown'):client.submit('start',workflow='reference_baffle',parameters={})
                self.assertEqual(transport.call_count,1)
            restored=TaskClient({},client.binding,journal)
            with patch('clients.plugin_panel.call',return_value=dict(phase='running',request_id=request['request_id'],task_id=request['request_id'])) as transport:
                restored.refresh()
                self.assertEqual(transport.call_args.args[1:3],('GET','/receipts/'+request['request_id']))
                self.assertTrue(restored.record['pending'])

    def test_missing_or_delayed_review_never_enables_unseen_confirmation(self):
        with tempfile.TemporaryDirectory() as folder:
            journal = Path(folder)/'client.json'
            client = TaskClient({}, {}, journal)
            client.record = {'task_id':'t','request_id':'r','pending':True,'binding':{}}
            journal.write_text(json.dumps(client.record))
            state = {'run_id':'run','revision':5,'status':'waiting_confirmation',
                     'pending_confirmation':{'step':'rim','fingerprint':'mismatched'}}
            review = {'task_id':'t','state':state,'reports':[{'run_id':'run','step':{'id':'rim'}}]}
            for response in (TimeoutError(),review,dict(review,task_id='other')):
                with patch('clients.plugin_panel.call',side_effect=[dict(phase='returned',request_id='r',task_id='t'),response]) as transport:
                    with self.assertRaises((ValueError,TimeoutError)):
                        client.refresh()
                    self.assertEqual(transport.call_args_list[-1].args[1:],('GET','/tasks/t/review'))
                    self.assertIsNone(client.snapshot)
                    self.assertTrue(TaskClient({}, {}, journal).record['pending'])
                    with self.assertRaises(ValueError):
                        client.confirm('reviewer')
            def delayed(connection, method, route):
                if route == '/receipts/r':
                    return dict(phase='returned',request_id='r',task_id='t')
                client.record = dict(client.record, request_id='new')
                return {'task_id':'t','state':{'status':'completed'},'reports':[]}
            with patch('clients.plugin_panel.call',side_effect=delayed):
                with self.assertRaisesRegex(ValueError, '旧请求'):
                    client.refresh()
            self.assertIsNone(client.snapshot)
            self.assertEqual(client.record['request_id'],'new')

    def test_confirm_uses_server_revision_and_fingerprint(self):
        with tempfile.TemporaryDirectory() as folder:
            client=TaskClient({}, {'pid':123,'document':'D:/owned.CATPart'},Path(folder)/'client.json')
            with self.assertRaises(ValueError):client.confirm('user')
            client.record={'task_id':'a'*32}
            client.snapshot={'state':{'revision':9,'pending_confirmation':{'fingerprint':'actual-report'}}}
            with patch('clients.plugin_panel.call') as transport:
                client.confirm('user-authorized-automatic-technical-confirmation')
            request=transport.call_args.args[3]
            self.assertEqual(request['expected_revision'],9)
            self.assertEqual(request['fingerprint'],'actual-report')
            self.assertEqual(request['task_id'],'a'*32)
            self.assertNotIn('rules',request)

    def test_cat_env_keeps_original_paths(self):
        root=Path(__file__).resolve().parents[1]
        spec=importlib.util.spec_from_file_location('configure',root/'clients/caa/configure.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        original='PATH=D:/catia/bin;%PATH%\nCATInstallPath=D:/catia/win_b64\nUnrelated=original\n'
        value=module.environment_text(original,{'PATH':'D:/plugin/bin','CATInstallPath':'D:/plugin','CATDLLPath':'D:/plugin/bin'})
        self.assertIn('PATH=D:/plugin/bin;D:/catia/bin;%PATH%',value)
        self.assertIn('CATInstallPath=D:/plugin;D:/catia/win_b64',value)
        self.assertIn('Unrelated=original',value)
        self.assertIn('CATDLLPath=D:/plugin/bin',value)

    def test_isolated_settings_keep_normal_profile_without_overwriting(self):
        from clients.caa.configure import seed_settings
        import hashlib
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'normal'; source.mkdir()
            (source / 'Licensing.CATSettings').write_bytes(b'original-selection')
            (source / 'FrameGeneral.CATSettings').write_bytes(b'original-window-preferences')
            (source / 'session.log').write_text('not settings')
            target = root / 'isolated'
            receipt = seed_settings(source, target)
            self.assertEqual(len(receipt['files']), 2)
            for item in receipt['files']:
                self.assertEqual((target/item['name']).read_bytes(), (source/item['name']).read_bytes())
                self.assertEqual(hashlib.sha256((target/item['name']).read_bytes()).hexdigest(), item['sha256'])
            self.assertFalse((target/'session.log').exists())
            (target/'Licensing.CATSettings').write_bytes(b'session-owned')
            with self.assertRaises(FileExistsError):seed_settings(source, target)
            self.assertEqual((target/'Licensing.CATSettings').read_bytes(), b'session-owned')
            self.assertEqual((source/'Licensing.CATSettings').read_bytes(), b'original-selection')
            empty = root/'empty'; empty.mkdir()
            with self.assertRaisesRegex(ValueError,'empty profile'):seed_settings(empty, root/'invalid')
            self.assertFalse((root/'invalid').exists())


if __name__=='__main__':unittest.main()
