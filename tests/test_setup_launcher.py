"""启动配置契约；不启动CATIA、模型服务或实际GUI。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from unittest.mock import Mock
from clients import setup,entrypoint


class SetupTests(unittest.TestCase):
    def test_temporary_panel_binds_saved_standard_host_before_launch(self):
        from ai_cad import cad_session
        import pythoncom
        session=self.root/'session';(session/'service').mkdir(parents=True)
        (session/'service/connection.json').write_text('{}')
        catia=self.root/'catia/win_b64'
        document=self.root/'中文 工作.CATPart';document.write_bytes(b'fixture')
        app=Mock(FullName=str(catia/'code/bin/CNEXT.exe'))
        app.ActiveDocument=Mock(FullName=str(document),Saved=True)
        with patch('clients.setup.call'),patch.object(pythoncom,'CoInitialize'),patch.object(pythoncom,'CoUninitialize') as release,patch.object(cad_session,'connect',return_value=app),patch.object(cad_session,'application_processes',return_value=[123]),patch.object(cad_session,'bound_connector') as bound,patch('clients.setup.subprocess.Popen') as spawn:
            setup.launch_task_panel(self.root,session,catia)
            bound.assert_called_once_with({'pid':123,'document':str(document.resolve())})
            args=spawn.call_args.args[0]
            self.assertEqual(args[args.index('--document')+1],str(document.resolve()))
            self.assertIn('panel',args);self.assertNotIn('service',args)
            release.assert_called_once()
            spawn.reset_mock();app.ActiveDocument.Saved=False
            with self.assertRaisesRegex(ValueError,'保存'):
                setup.launch_task_panel(self.root,session,catia)
            spawn.assert_not_called()
            app.ActiveDocument.Saved=True;app.FullName=str(self.root/'other/CNEXT.exe')
            with self.assertRaisesRegex(ValueError,'安装目录'):
                setup.launch_task_panel(self.root,session,catia)
            spawn.assert_not_called()

    def test_stop_waits_for_normal_exit_and_never_terminates_process(self):
        session=self.root/'session';(session/'service').mkdir(parents=True)
        (session/'service/connection.json').write_text('{"url":"http://127.0.0.1:1234","token":"fixture"}')
        process=Mock()
        with patch('clients.setup.call',return_value={'status':'stopping'}):setup.stop_service(session,process)
        process.wait.assert_called_once_with(timeout=15)
        process.terminate.assert_not_called();process.kill.assert_not_called()
        process.reset_mock()
        with patch('clients.setup.call',side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):setup.stop_service(session,process)
        process.wait.assert_not_called();process.terminate.assert_not_called()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='AI CAD 设置 ');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        for name in ('clients/workflows.json','config/workflows.json','skills/steering-wheel-design/SKILL.md',
                     'catia/win_b64/code/bin/CATSTART.exe'):
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{}')
        self.settings={'catia':str(self.root/'catia'),'endpoint':'http://127.0.0.1:11434/v1',
                       'model':'test-model','mode':'local','base_env':'','settings_source':''}
    def test_no_arguments_selects_setup_without_changing_business_entry(self):
        with patch.object(sys,'argv',['ai-cad']),patch('clients.setup.main',return_value=7) as run:
            self.assertEqual(entrypoint.main(),7);run.assert_called_once()
    def test_secret_only_enters_child_environment(self):
        secret='unique-test-secret-not-for-disk'
        prepared=setup.prepare(self.root,self.root/'运行目录',self.settings,secret)
        self.assertEqual(prepared['environment']['AI_CAD_MODEL_API_KEY'],secret)
        self.assertNotIn(secret,str(prepared['command']))
        for path in prepared['session'].rglob('*'):
            if path.is_file():self.assertNotIn(secret,path.read_text(encoding='utf-8'))
        self.assertFalse(prepared['native'])
        self.assertEqual(prepared['catia'],self.root/'catia/win_b64')
    def test_public_endpoint_requires_cloud_mode_and_https(self):
        self.settings['endpoint']='https://model.example/v1'
        with self.assertRaises(ValueError):setup.prepare(self.root,self.root/'run',self.settings,'key')
        self.assertFalse((self.root/'run').exists())
        self.settings['mode']='cloud'
        prepared=setup.prepare(self.root,self.root/'run',self.settings,'key')
        self.assertIn('--allow-cloud',prepared['command'])
    def test_partial_native_runtime_cannot_report_installation(self):
        (self.root/'native/win_b64').mkdir(parents=True)
        with self.assertRaisesRegex(ValueError,'不完整'):setup.prepare(self.root,self.root/'run',self.settings,'')
    def test_frozen_command_never_uses_source_python_script(self):
        executable=self.root/'ai-cad.exe'
        with patch.object(sys,'frozen',True,create=True),patch.object(sys,'executable',str(executable)):
            prepared=setup.prepare(self.root,self.root/'run',self.settings,'')
        self.assertEqual(prepared['command'][:2],[str(executable),'service'])
        self.assertNotIn('entrypoint.py',' '.join(prepared['command']))
        self.assertIn(str(self.root/'config/workflows.json'),prepared['command'])


if __name__=='__main__':unittest.main()
