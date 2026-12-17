"""验证开发包包含真实流程运行资源；不生成包或声称部署验收。"""
import importlib.util
from pathlib import Path
import unittest
import tempfile
import json
import subprocess
import sys
import io
from contextlib import redirect_stderr
from unittest.mock import patch


class PackageTests(unittest.TestCase):
    def test_release_requires_only_runtime_resources_and_no_sources(self):
        from tools.build_steering_package import verify_release_files
        extensions = {'ai_cad._assets': '_assets.pyd'}
        files = ['_internal/ai_cad/_assets.pyd', 'ai-cad.exe', 'native/client.dll']
        verify_release_files(files, extensions)
        for name in ['src/part.CPP','native/source.h','config/test.py','debug.pdb','app.mk',
                     '.env.local','env.local','_internal/ai_cad/steering_wheel/workflows/raw.json',
                     '_internal/ai_cad/cad_native/README.md', 'config/workflows/data.json',
                     'skills/steering-wheel-design/SKILL.md', '_internal/ai_cad/capabilities.json']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify_release_files(files + [name], extensions)
        with self.assertRaises(ValueError):
            verify_release_files(files[1:], extensions)

    def test_embedded_data_and_skill_roundtrip_and_rejection(self):
        from ai_cad import resources
        from tools.compile_core import pack_assets
        content = '方向盘核验'.encode('utf8') * 10000
        code = pack_assets({'skill':content})
        self.assertNotIn('方向盘核验',code)
        namespace = {}
        exec(code,namespace)
        self.assertEqual(namespace['read']('skill'), content.decode())
        namespace['_records']['skill'] = ('incorrect', namespace['_records']['skill'][1])
        with self.assertRaises(ValueError):
            namespace['read']('skill')
        with patch.object(sys,'frozen',True,create=True), patch.object(resources,'embedded',return_value='内部技能'):
            self.assertEqual(resources.skill_text(resources.SKILL_ID, '.'),'内部技能')
            with self.assertRaises(ValueError):
                resources.skill_text('external.md','.')

    def test_duplicate_core_in_executable_rejected(self):
        from tools.build_steering_package import verify_archive
        with patch('PyInstaller.archive.readers.CArchiveReader') as reader:
            reader.return_value.open_embedded_archive.return_value.toc = {'ai_cad.interaction': ()}
            with self.assertRaises(ValueError):
                verify_archive('example.exe', {'ai_cad.interaction':'interaction.pyd'})

    def test_chinese_guide_matches_reader_actions_and_package_readme(self):
        from tools.user_manual import sections, write_manual, TITLE, FILENAME
        from pypdf import PdfReader
        source = Path(__file__).resolve().parents[1] / 'clients/PACKAGE_README.md'
        text = source.read_text(encoding='utf-8')
        self.assertEqual(FILENAME, '用户指南.pdf')
        self.assertIn(f'[打开用户指南]({FILENAME})', text)
        self.assertNotRegex(text, r'第\s*\d+\s*步|\d+\s*(毫米|mm)|参数|校验|流程演示|用户手册|核对新件选区|截交曲线')
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / FILENAME
            write_manual(source, pdf, 'AI_CAD_v0.5.6_20261217')
            doc = PdfReader(pdf)
            self.assertEqual(doc.metadata.title, TITLE)
            self.assertEqual(len(doc.pages), 4)
            self.assertEqual([item.title for item in doc.outline],
                             [title for title, _, _ in sections(text)])
            for page, (title, summary, rows) in zip(doc.pages, sections(text), strict=True):
                content = ''.join(page.extract_text().split())
                self.assertIn('v0.5.6', content)
                self.assertNotIn('USERGUIDE', content.upper())
                for part in [title, summary, *(s for heading, ps in rows for s in [heading, *ps])]:
                    self.assertIn(''.join(part.removeprefix('> ').split()), content)
            self.assertIn('辐板太厚了，薄一点', text)
            self.assertIn('打开组件目录', text)

    def test_guide_rejects_bilingual_heading_and_untranslated_body(self):
        from tools.user_manual import sections
        source = Path(__file__).resolve().parents[1] / 'clients/PACKAGE_README.md'
        text = source.read_text(encoding='utf-8')
        for bad in (text.replace('安装并打开插件', '安装并打开插件 | Install'),
                    text + '\nClick here to start.', text + '\n### 空标题'):
            with self.assertRaises(ValueError):
                sections(bad)

    def test_zip_lock_is_retried_without_rebuilding_or_moving_directory_again(self):
        root=Path(__file__).resolve().parents[1]
        spec=importlib.util.spec_from_file_location('package_builder',root/'tools/build_steering_package.py')
        builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
        with tempfile.TemporaryDirectory() as directory:
            parent=Path(directory);stage=parent/'stage';stage.mkdir()
            staged_zip=parent/'stage.zip';staged_zip.write_bytes(b'archive')
            original=Path.rename;calls=[]
            def rename(source,destination):
                calls.append(source)
                if source==staged_zip and calls.count(source)==1:
                    error=PermissionError('ZIP temporarily locked');error.winerror=32;raise error
                return original(source,destination)
            with patch.object(Path,'rename',rename),patch.object(builder.time,'sleep'):
                builder.publish(stage,parent/'release',staged_zip,parent/'release.zip')
            self.assertEqual(calls,[stage,staged_zip,staged_zip])
            self.assertEqual((parent/'release.zip').read_bytes(),b'archive')

    def test_rollback_failure_preserves_original_error_and_artifact_locations(self):
        root=Path(__file__).resolve().parents[1]
        spec=importlib.util.spec_from_file_location('package_builder',root/'tools/build_steering_package.py')
        builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
        with tempfile.TemporaryDirectory() as directory:
            parent=Path(directory);stage=parent/'stage';stage.mkdir()
            output=parent/'release';staged_zip=parent/'stage.zip';staged_zip.write_bytes(b'archive')
            original=Path.rename;publish_error=OSError('ZIP publication failure')
            rollback_error=PermissionError('rollback locked');rollback_error.winerror=5
            def rename(source,destination):
                if source==staged_zip:raise publish_error
                if source==output:raise rollback_error
                return original(source,destination)
            diagnostics=io.StringIO()
            with patch.object(Path,'rename',rename),patch.object(builder.time,'sleep') as sleep,redirect_stderr(diagnostics):
                with self.assertRaises(OSError) as caught:
                    builder.publish(stage,output,staged_zip,parent/'release.zip')
            self.assertIs(caught.exception,publish_error)
            self.assertEqual(sleep.call_count,4)
            self.assertIn(str(output),diagnostics.getvalue())
            self.assertIn(str(staged_zip),diagnostics.getvalue())
            self.assertTrue(output.is_dir());self.assertTrue(staged_zip.is_file())
            self.assertFalse((parent/'release.zip').exists())

    def test_publish_does_not_expose_zip_when_directory_is_locked(self):
        root=Path(__file__).resolve().parents[1]
        spec=importlib.util.spec_from_file_location('package_builder',root/'tools/build_steering_package.py')
        builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
        with tempfile.TemporaryDirectory() as directory:
            parent=Path(directory);stage=parent/'stage';stage.mkdir()
            staged_zip=parent/'stage.zip';staged_zip.write_bytes(b'archive')
            error=PermissionError('locked');error.winerror=5
            with patch.object(Path,'rename',side_effect=error) as rename,patch.object(builder.time,'sleep') as sleep:
                with self.assertRaises(PermissionError):
                    builder.publish(stage,parent/'release',staged_zip,parent/'release.zip')
                self.assertEqual(rename.call_count,5)
                self.assertEqual([item.args[0] for item in sleep.call_args_list],[2,5,10,15])
            self.assertTrue(staged_zip.exists())
            self.assertFalse((parent/'release.zip').exists())
            builder.publish(stage,parent/'release',staged_zip,parent/'release.zip')
            self.assertTrue((parent/'release').is_dir())
            self.assertTrue((parent/'release.zip').is_file())

    def test_failed_frozen_check_never_publishes_output(self):
        root=Path(__file__).resolve().parents[1]
        spec=importlib.util.spec_from_file_location('package_builder',root/'tools/build_steering_package.py')
        builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'release'
            def frozen(root, work, target):
                target.mkdir()
                (target/'ai-cad.exe').write_bytes(b'fixture')
                return {}
            error = subprocess.CalledProcessError(1, ['ai-cad.exe','check'])
            with patch.object(sys,'argv',['builder','--output',str(output),'--zip']), patch.object(
                    builder,'freeze', side_effect=frozen), patch.object(builder.subprocess,'run',side_effect=error) as run:
                with self.assertRaises(subprocess.CalledProcessError):builder.main()
                self.assertEqual(run.call_args.args[0][-1], 'check')
            self.assertFalse(output.exists())
            self.assertFalse(output.with_suffix('.zip').exists())
            self.assertEqual(len(list(Path(directory).glob('.release.building-*'))),1)

    def test_deployment_rewrites_internal_paths_without_changing_rules(self):
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location('package_builder', root/'tools/build_steering_package.py')
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        with tempfile.TemporaryDirectory(prefix='交付 空格 ') as directory:
            target=Path(directory)
            definitions = builder.deploy_workflows(root,target)
            from ai_cad.server import load_workflows
            path = target/'config/workflows.json'
            self.assertEqual(set(json.loads(path.read_text('utf8'))), {'input_paths'})
            self.assertFalse((target/'config/workflows').exists())
            with patch.object(sys,'frozen',True,create=True), patch('ai_cad.resources.embedded', return_value=json.dumps(definitions)):
                deployed=load_workflows(path)
                path.write_text('{"workflows":{}}', encoding='utf8')
                with self.assertRaises(ValueError):
                    load_workflows(path)
            original=load_workflows(root/'clients/workflows.json')
            self.assertEqual(set(original),set(deployed))
            for name, flow in deployed.items():
                for identity, obj in flow.get('external_objects',{}).items():
                    self.assertTrue(Path(obj['path']).is_relative_to(target/'inputs'))
                    self.assertEqual(obj['sha256'],original[name]['external_objects'][identity]['sha256'])
                    obj['path']=original[name]['external_objects'][identity]['path']
                self.assertEqual(flow,original[name])

    def test_registered_workflow_runtime_resources_are_included(self):
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location('package_builder', root/'tools/build_steering_package.py')
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        selected = {p.resolve().relative_to(root).as_posix() for p in builder.package_files(root)}
        self.assertTrue({'clients/PACKAGE_README.md', 'tools/user_manual.py'} <= selected)
        for name in ('section9_profile.json', 'section_pair_profiles.json',
                     'reference_rim_bridges.json'):
            self.assertIn('src/ai_cad/steering_wheel/'+name, selected)
        self.assertFalse(any(p.startswith(('runs/', 'archive/', 'examples/')) for p in selected))
        self.assertFalse(any('reference_armature_flow.json' in p or
                             'reference_baffle_flow.json' in p or
                             'reference_spoke_flow.json' in p for p in selected))
        self.assertIn('clients/plugin_panel.py', selected)
        self.assertIn('clients/caa/configure.py', selected)

    def test_native_runtime_requires_complete_explicit_project_artifacts(self):
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location('package_builder', root/'tools/build_steering_package.py')
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        with tempfile.TemporaryDirectory() as name:
            runtime = Path(name)
            with self.assertRaisesRegex(ValueError, 'missing'):
                builder.native_files(runtime)
            paths = ['code/bin/AiCadClient.dll', 'code/bin/AiCadNativeRead.dll',
                     'code/bin/AiCadNativeCommands.dll', 'code/dictionary/AICADClient.dico',
                     'resources/msgcatalog/AiCadHeader.CATRsc', 'resources/msgcatalog/AiCadHeader.CATNls',
                     'resources/msgcatalog/AiCadAddin.CATNls',
                     'resources/graphic/icons/normal/I_AiCadSteeringWheel.bmp']
            for relative in paths+['code/bin/CNEXT.exe', 'settings/Licensing.CATSettings']:
                path=runtime/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'fixture')
            selected=builder.native_files(runtime)
            self.assertEqual({str(source.relative_to(runtime)).replace('\\','/') for source,_ in selected}, set(paths))
            self.assertTrue(all(destination.is_relative_to(Path('native/win_b64')) for _,destination in selected))


if __name__ == '__main__':
    unittest.main()
