import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from clients.plugin_panel import TaskClient


class PluginClientTests(unittest.TestCase):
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
            with patch('clients.plugin_panel.call',return_value={'phase':'running'}) as transport:
                restored.refresh()
                self.assertEqual(transport.call_args.args[1:3],('GET','/receipts/'+request['request_id']))
                self.assertTrue(restored.record['pending'])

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


if __name__=='__main__':unittest.main()
