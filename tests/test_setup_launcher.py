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
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='AI CAD 设置 ');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        for name in ('clients/workflows.json','config/workflows.json','skills/steering-wheel-design/SKILL.md',
                     'catia/win_b64/code/bin/CATSTART.exe'):
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{}')
        self.settings={'catia':str(self.root/'catia'),'endpoint':'http://127.0.0.1:11434/v1',
                       'model':'test-model','mode':'local','base_env':'','settings_source':''}
    def test_plugin_environment_inherits_selected_install_and_setting_path(self):
        envdir=self.root/'catia/CATEnv';envdir.mkdir()
        settingsdir=self.root/'user-settings';settingsdir.mkdir()
        envfile=envdir/'CATIA_standard.txt'
        envfile.write_text('CATInstallPath='+str(self.root/'catia/win_b64')+'\nCATUserSettingPath='+str(settingsdir),encoding='utf-8')
        (envdir/'CAA_RADE.txt').write_bytes(envfile.read_bytes())
        resolved=setup.plugin_environment(self.settings)
        self.assertEqual(resolved['base_env'],str(envfile))
        self.assertEqual(resolved['settings_source'],str(settingsdir))
        self.assertEqual(self.settings['base_env'],'')
        (envdir/'CATIA_other.txt').write_bytes(envfile.read_bytes())
        with self.assertRaisesRegex(ValueError,'无法唯一'):setup.plugin_environment(self.settings)
        self.settings.update(base_env=str(envfile),settings_source=str(settingsdir))
        self.assertEqual(setup.plugin_environment(self.settings),self.settings)

    def test_no_arguments_selects_setup_without_changing_business_entry(self):
        with patch.object(sys,'argv',['ai-cad']),patch('clients.setup.main',return_value=7) as run:
            self.assertEqual(entrypoint.main(),7);run.assert_called_once()
    def test_secret_only_enters_child_environment(self):
        self.settings.update(mode='cloud',endpoint='https://example.invalid/v1')
        secret='unique-test-secret-not-for-disk'
        prepared=setup.prepare(self.root,self.root/'运行目录',self.settings,secret)
        self.assertEqual(prepared['environment']['AI_CAD_MODEL_API_KEY'],secret)
        self.assertNotIn(secret,str(prepared['command']))
        for path in prepared['session'].rglob('*'):
            if path.is_file():self.assertNotIn(secret,path.read_text(encoding='utf-8'))
        self.assertFalse(prepared['native'])
        self.assertEqual(prepared['catia'],self.root/'catia/win_b64')
    def test_cloud_mode_cannot_forward_key_to_local_default(self):
        with self.assertRaisesRegex(ValueError,'本地模型'):
            setup.prepare(self.root,self.root/'run',dict(self.settings,mode='cloud'),'key')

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
