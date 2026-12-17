"""部署生命周期：真实文件与DPAPI，服务/宿主启动用替身，不碰业务模型。"""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from clients import installation as product


class MaintenanceTests(unittest.TestCase):
    def test_open_launcher_blocks_before_removing_any_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)/'data'
            root = Path(tmp)/'product'
            root.mkdir()
            data.mkdir()
            exe = root/'ai-cad.exe'
            exe.write_bytes(b'locked')
            product.write(data/'installation.json', {'root': str(root)})
            with patch('win32com.client.GetObject') as wmi:
                query = wmi.return_value.ExecQuery
                query.side_effect = [[], [Mock(ExecutablePath=str(exe))],
                                     [], [Mock(ExecutablePath=str(data/exe.name))]]
                with self.assertRaisesRegex(ValueError, '启动提示'):
                    product.uninstall(data)
                self.assertEqual(exe.read_bytes(), b'locked')
                product._require_idle(data)


class InstallationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='AI CAD 安装 ')
        self.addCleanup(temp.cleanup); self.root = Path(temp.name)
        self.source = self.root/'发行包'; self.target = self.root/'用户 程序'; self.data = self.root/'配置'
        self.source.mkdir()
        files = {}
        for name, content in {'ai-cad.exe': b'fake-executable', 'config/workflows.json': b'{}',
                              'skills/steering-wheel-design/SKILL.md': b'skill'}.items():
            path = self.source/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(content)
            files[name] = hashlib.sha256(content).hexdigest()
        product.write(self.source/'package-manifest.json', {'files': files})
        catia = self.root/'CATIA/win_b64/code/bin'; catia.mkdir(parents=True)
        (catia/'CATSTART.exe').write_bytes(b'fake')
        self.settings = {'catia': str(self.root/'CATIA'), 'endpoint': 'http://127.0.0.1:11434/v1',
                         'model': 'fixture', 'mode': 'local', 'base_env': '', 'settings_source': ''}
        idle = patch.object(product, '_require_idle'); idle.start(); self.addCleanup(idle.stop)

    def install(self):
        return product.install(self.source, self.target, self.data, self.settings,
                               'test-secret' if self.settings['mode']=='cloud' else '')

    def newer(self):
        import shutil
        original=self.install()
        new=self.root/'新版'
        shutil.copytree(self.source,new)
        self.source.rename(self.root/'不再使用')
        (new/'ai-cad.exe').write_bytes(b'new')
        manifest=product.read(new/'package-manifest.json')
        manifest['version']='0.5.7'
        manifest['files']['ai-cad.exe']=hashlib.sha256(b'new').hexdigest()
        product.write(new/'package-manifest.json',manifest)
        return original,new

    def test_upgrade_and_repair_without_old_source(self):
        old,new=self.newer()
        self.assertEqual(product.package_action(new,old),'升级产品')
        business=self.target/'客户成果.CATPart'
        business.write_bytes(b'part')
        retained=self.data/'model-key.dpapi'
        retained.write_bytes(b'ciphertext')
        current=product.install(new,self.target,self.data,self.settings,'',replace_hash=old['package_hash'])
        self.assertEqual(current['version'],'0.5.7')
        self.assertEqual(product.package_action(new,current),'修复产品')
        exe=self.target/'ai-cad.exe'
        self.assertEqual(exe.read_bytes(),b'new')
        exe.write_bytes(b'broken')
        fixed=product.install(new,self.target,self.data,self.settings,'',replace_hash=current['package_hash'])
        self.assertEqual(exe.read_bytes(),b'new')
        self.assertEqual((Path(fixed['preserved_files'])/'ai-cad.exe').read_bytes(),b'broken')
        product.uninstall(self.data)
        self.assertEqual(business.read_bytes(),b'part')
        self.assertEqual(retained.read_bytes(),b'ciphertext')

    def test_upgrade_failure_restores_original(self):
        old,new=self.newer()
        shortcut=self.data/'CATIA - AI CAD.lnk'
        shortcut.write_bytes(b'original')
        def fail(*args, **kwargs):
            shortcut.write_bytes(b'changed')
            raise ValueError('failure')
        with patch('clients.setup.prepare',side_effect=fail), self.assertRaisesRegex(ValueError,'failure'):
            product.install(new,self.target,self.data,self.settings,'',replace_hash=old['package_hash'])
        self.assertEqual(shortcut.read_bytes(),b'original')
        self.assertEqual(product.read(self.data/'installation.json'),old)
        for name,digest in old['files'].items():
            self.assertEqual(hashlib.sha256((self.target/name).read_bytes()).hexdigest(),digest)

    def test_corrupt_upgrade_never_touches_old_install(self):
        old,new=self.newer()
        (new/'ai-cad.exe').write_bytes(b'changed')
        with patch.object(product,'_require_idle') as idle, self.assertRaisesRegex(ValueError,'校验失败'):
            product.install(new,self.target,self.data,self.settings,'',replace_hash=old['package_hash'])
        idle.assert_not_called()
        self.assertEqual((self.target/'ai-cad.exe').read_bytes(),b'fake-executable')

    def test_service_shutdown_authenticated_and_busy_preserved(self):
        import os
        record=self.install()
        connection=self.data/'sessions/example/service/connection.json'
        product.write(connection,dict(url='http://127.0.0.1:1', token='fixture'))
        process=self.data/'service-process.json'
        product.write(process,dict(pid=os.getpid(),connection=str(connection),package_hash=record['package_hash']))
        with patch('win32process.GetModuleFileNameEx',return_value=str(self.target/'ai-cad.exe')), patch.object(product,'call') as call:
            call.side_effect=RuntimeError('busy')
            with self.assertRaisesRegex(ValueError,'任务'):
                product.stop(self.data)
            self.assertTrue(process.exists())
            call.side_effect=None
            with patch('win32process.EnumProcesses',side_effect=[[os.getpid()],[]]):
                product.stop(self.data)
            call.assert_called_with(product.read(connection),'POST','/shutdown',{})
            self.assertFalse(process.exists())

    def test_local_install_and_start_do_not_read_or_forward_cloud_secrets(self):
        self.install()
        self.assertFalse((self.data/'model-key.dpapi').exists())
        (self.data/'model-key.dpapi').write_bytes(b'not a credential')
        def spawn(args, **kwargs):
            for key in ('AI_CAD_MODEL_API_KEY', 'QWEN_API_KEY', 'DASHSCOPE_API_KEY'):
                self.assertNotIn(key,kwargs['env'])
            self.assertNotIn('--allow-cloud',args)
            workspace = Path(args[args.index('--workspace')+1])
            product.write(workspace/'connection.json',{'url':'http://127.0.0.1:1','token':'fixture'})
            return Mock(pid=123)
        with patch.dict('os.environ',{'AI_CAD_MODEL_API_KEY':'inherited','QWEN_API_KEY':'external',
                                      'DASHSCOPE_API_KEY':'other'}), patch('win32crypt.CryptUnprotectData',
                side_effect=AssertionError), patch('win32process.EnumProcesses',return_value=[]), patch.object(
                product,'call'), patch.object(product.subprocess,'Popen',side_effect=spawn):
            self.assertTrue(product.ensure_service(self.data/'installation.json').exists())
        self.assertEqual((self.data/'model-key.dpapi').read_bytes(),b'not a credential')

    def test_switch_and_reinstall_bind_secret_to_cloud_base_url(self):
        self.install()
        cloud = dict(self.settings,mode='cloud',endpoint='https://example.invalid/v1')
        product.configure_model(self.data,cloud,'fixture-key')
        product.configure_model(self.data,self.settings,'')
        self.assertEqual(product.model_key(self.data,self.settings),'')
        for different in ('https://example.invalid/v2','https://other.invalid/v1','https://example.invalid:444/v1'):
            with self.assertRaisesRegex(ValueError,'API Key'):
                product.configure_model(self.data,dict(cloud,endpoint=different),'')
            self.assertEqual(product.read(self.data/'installation.json')['settings'],self.settings)
        product.uninstall(self.data)
        with self.assertRaisesRegex(ValueError,'API Key'):
            product.install(self.source,self.target,self.data,dict(cloud,endpoint=different),'')
        self.assertFalse(self.target.exists())
        product.install(self.source,self.target,self.data,dict(cloud,endpoint=cloud['endpoint']+'/'),'')
        self.assertEqual(product.model_key(self.data,cloud),'fixture-key')
        product.uninstall(self.data,clear_settings=True)
        self.assertFalse((self.data/'model-key.dpapi').exists())

    def test_legacy_unbound_key_requires_reentry_for_cloud_only(self):
        import win32crypt
        self.data.mkdir()
        original = win32crypt.CryptProtectData(b'old','AI CAD model key',None,None,None,0)
        (self.data/'model-key.dpapi').write_bytes(original)
        cloud = dict(self.settings,mode='cloud',endpoint='https://example.invalid/v1')
        with self.assertRaisesRegex(ValueError,'API Key'):
            product.install(self.source,self.target,self.data,cloud,'')
        self.install()
        self.assertEqual((self.data/'model-key.dpapi').read_bytes(),original)
        product.configure_model(self.data,cloud,'new')
        self.assertEqual(product.model_key(self.data,cloud),'new')

    def test_model_configuration_before_install_has_actionable_error(self):
        with self.assertRaisesRegex(ValueError,'尚未安装'):
            product.configure_model(self.data,self.settings,'')
        self.assertFalse(self.data.exists())

    def test_install_copies_manifest_only_and_protects_key(self):
        self.settings.update(mode='cloud',endpoint='https://example.invalid/v1')
        (self.source/'unlisted-secret.env').write_text('do not deploy')
        record = self.install()
        self.assertFalse(record['plugin_configured'])
        self.assertFalse((self.target/'unlisted-secret.env').exists())
        self.assertEqual(product.model_key(self.data,self.settings), 'test-secret')
        self.assertNotIn('test-secret', (self.data/'installation.json').read_text(encoding='utf-8'))
        self.assertNotIn(b'test-secret', (self.data/'model-key.dpapi').read_bytes())

    def test_corrupt_or_escaping_package_is_rejected_before_copy(self):
        (self.source/'ai-cad.exe').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, '校验'): self.install()
        self.assertFalse(self.target.exists())
        product.write(self.source/'package-manifest.json', {'files': {'../escape': '', 'ai-cad.exe': ''}})
        with self.assertRaisesRegex(ValueError, '越界'): self.install()

    def test_uninstall_preserves_user_results_and_modified_files(self):
        self.install()
        (self.target/'客户模型.CATPart').write_bytes(b'business')
        (self.target/'config/workflows.json').write_text('user edit')
        preserved = product.uninstall(self.data, clear_settings=True)
        self.assertEqual(preserved, ['config/workflows.json'])
        self.assertEqual((self.target/'客户模型.CATPart').read_bytes(), b'business')
        self.assertFalse((self.target/'ai-cad.exe').exists())
        self.assertFalse((self.data/'model-key.dpapi').exists())
        self.assertFalse((self.data/'installation.json').exists())

    def test_uninstall_then_reinstall_same_directory(self):
        self.install(); product.uninstall(self.data)
        self.assertFalse(self.target.exists())
        self.install()
        self.assertTrue((self.data/'installation.json').exists())

    def test_reinstall_over_empty_old_release_directories(self):
        self.install()
        (self.target/'skills/old/unused').mkdir(parents=True)
        product.uninstall(self.data)
        self.assertTrue(self.target.exists())
        self.install()
        self.assertTrue((self.target/'ai-cad.exe').is_file())

    def test_first_install_keeps_unknown_file_in_nested_directory(self):
        nested = self.target/'skills/old'
        nested.mkdir(parents=True)
        sample = nested/'input.CATPart'
        sample.write_bytes(b'customer')
        with self.assertRaisesRegex(ValueError,'未登记文件'):
            self.install()
        self.assertEqual(sample.read_bytes(), b'customer')
        self.assertFalse((self.target/'ai-cad.exe').exists())

    def test_busy_maintenance_does_not_delete_files(self):
        self.install()
        with patch.object(product, '_require_idle', side_effect=ValueError('busy')):
            with self.assertRaises(ValueError): product.uninstall(self.data)
        self.assertTrue((self.target/'ai-cad.exe').exists())

    def test_reuses_authenticated_live_service_and_refuses_uncertain_result(self):
        self.install()
        connection = self.data/'connection.json'; product.write(connection, {'url': 'http://127.0.0.1:1', 'token': 'fixture'})
        record = product.read(self.data/'installation.json')
        product.write(self.data/'service-process.json', {'pid': 123, 'package_hash': record['package_hash'], 'connection': str(connection)})
        with patch('win32process.EnumProcesses', return_value=[123]), patch.object(product, 'call') as call, patch.object(product.subprocess, 'Popen') as spawn:
            self.assertEqual(product.ensure_service(self.data/'installation.json'), connection)
            self.assertEqual(product.ensure_service(self.data/'installation.json'), connection)
            spawn.assert_not_called()
            call.side_effect = TimeoutError
            with self.assertRaises(TimeoutError): product.ensure_service(self.data/'installation.json')
            spawn.assert_not_called()

    def test_other_installation_service_reports_action_without_retry_or_shutdown(self):
        from clients import entrypoint
        from ai_cad.application import BusyError
        import winerror
        self.install()
        with patch('sys.argv',['ai-cad','service']),patch('ai_cad.server.main',side_effect=BusyError('conflict')):
            code=entrypoint.main()
        self.assertEqual(code,winerror.ERROR_ALREADY_EXISTS)
        process=Mock(pid=123)
        process.poll.return_value=code
        with patch.object(product.subprocess,'Popen',return_value=process) as spawn,patch.object(product,'call') as http:
            with self.assertRaisesRegex(ValueError,'原安装.*正常停止服务'):
                product.ensure_service(self.data/'installation.json')
            spawn.assert_called_once()
            http.assert_not_called()
            process.kill.assert_not_called()

    def test_cold_start_uses_installed_exe_and_no_secret_in_arguments(self):
        self.settings.update(mode='cloud',endpoint='https://example.invalid/v1')
        self.install()
        process = Mock(pid=123); process.poll.return_value = None
        def spawn(args, **kwargs):
            self.assertEqual(args[:2], [str(self.target/'ai-cad.exe'), 'service'])
            self.assertNotIn('test-secret', str(args))
            self.assertEqual(kwargs['env']['AI_CAD_MODEL_API_KEY'], 'test-secret')
            workspace = Path(args[args.index('--workspace')+1])
            product.write(workspace/'connection.json', {'url': 'http://127.0.0.1:1', 'token': 'fixture'})
            return process
        with patch('win32process.EnumProcesses', return_value=[]), patch.object(product, 'call'), patch.object(product.subprocess, 'Popen', side_effect=spawn) as launch:
            connection = product.ensure_service(self.data/'installation.json')
            self.assertTrue(connection.exists()); self.assertEqual(launch.call_count, 1)

    def test_restart_keeps_task_root_and_rotates_connection(self):
        self.install()
        commands=[]
        def spawn(args, **kwargs):
            commands.append(args)
            product.write(Path(args[args.index('--workspace')+1])/'connection.json', {'url':'http://127.0.0.1:1','token':'test'})
            return Mock(pid=123)
        with patch('win32process.EnumProcesses', return_value=[]), patch.object(product,'call'), patch.object(product.subprocess,'Popen', side_effect=spawn):
            first=product.ensure_service(self.data/'installation.json')
            second=product.ensure_service(self.data/'installation.json')
        self.assertNotEqual(first,second)
        roots=[Path(cmd[cmd.index('--task-root')+1]) for cmd in commands]
        self.assertEqual(roots[0],roots[1])
        self.assertEqual(roots[0].parent,self.data/'tasks')

    def test_journal_survives_port_change_but_not_new_process_or_installation(self):
        import os
        from clients.plugin_panel import journal_identity
        binding={'pid':os.getpid()}
        connection={'url':'http://127.0.0.1:1','journal_scope':'installed'}
        initial=journal_identity(binding,connection)
        self.assertEqual(initial,journal_identity(binding,dict(connection,url='http://127.0.0.1:2')))
        self.assertNotEqual(initial,journal_identity(binding,dict(connection,journal_scope='other')))
        with patch('win32process.GetProcessTimes') as get_times:
            date=Mock()
            date.timestamp.return_value=123.0
            get_times.return_value={'CreationTime':date}
            self.assertNotEqual(initial,journal_identity(binding,connection))

    def test_model_configuration_preserves_key_and_refuses_host_change(self):
        self.settings.update(mode='cloud',endpoint='https://example.invalid/v1')
        self.install(); updated = dict(self.settings, model='new-model')
        product.configure_model(self.data, updated, '')
        self.assertEqual(product.read(self.data/'installation.json')['settings']['model'], 'new-model')
        self.assertEqual(product.model_key(self.data,self.settings), 'test-secret')
        with self.assertRaisesRegex(ValueError, 'CATIA'):
            product.configure_model(self.data, dict(updated, catia='other'), '')

    def test_native_install_uses_persistent_registration_without_starting_service(self):
        manifest = product.read(self.source/'package-manifest.json')
        for relative in ('code/bin/AiCadClient.dll','code/bin/AiCadNativeRead.dll','code/bin/AiCadNativeCommands.dll',
                         'code/dictionary/AICADClient.dico','resources/msgcatalog/AiCadHeader.CATRsc',
                         'resources/msgcatalog/AiCadHeader.CATNls','resources/msgcatalog/AiCadAddin.CATNls',
                         'resources/graphic/icons/normal/I_AiCadSteeringWheel.bmp'):
            name = 'native/win_b64/'+relative
            path = self.source/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b'fixture')
            manifest['files'][name] = hashlib.sha256(b'fixture').hexdigest()
        product.write(self.source/'package-manifest.json', manifest)
        self.settings.update(base_env=str(self.source/'package-manifest.json'), settings_source=str(self.source))
        with patch.object(product.subprocess, 'run', return_value=Mock(returncode=0, stdout=b'', stderr=b'')) as configure, patch.object(product, '_shortcut') as shortcut, patch.object(product.subprocess, 'Popen') as spawn:
            record = self.install()
            command = configure.call_args.args[0]
            self.assertIn('--installation', command); self.assertNotIn('--connection', command)
            self.assertTrue(record['plugin_configured'])
            shortcut.assert_called_once(); spawn.assert_not_called()

    def test_plugin_launch_without_open_document_starts_panel(self):
        self.install()
        registration = self.data/'installation.json'
        with patch('sys.argv', ['ai-cad', '--installation', str(registration), '--pid', '123']), patch.object(product, 'ensure_service', return_value=self.data/'connection.json'), patch.object(product.subprocess, 'call', return_value=0) as launch:
            self.assertEqual(product.main(), 0)
            command = launch.call_args.args[0]
            self.assertIn('panel', command)
            self.assertNotIn('--document', command)
            self.assertEqual(command[command.index('--pid')+1], '123')

    def test_version_mismatch_refuses_reusing_live_service(self):
        self.install()
        product.write(self.data/'service-process.json', {'pid': 123, 'package_hash': 'old'})
        with patch('win32process.EnumProcesses', return_value=[123]), patch.object(product.subprocess, 'Popen') as spawn:
            with self.assertRaisesRegex(ValueError, '版本'):
                product.ensure_service(self.data/'installation.json')
            spawn.assert_not_called()


if __name__ == '__main__': unittest.main()
