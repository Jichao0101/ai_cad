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
        from tools.build_steering_package import RUNTIME_DATA, verify_release_files
        files = ['_internal/' + name for name in RUNTIME_DATA] + ['ai-cad.exe', 'native/client.dll']
        verify_release_files(files)
        for name in ['src/part.CPP','native/source.h','config/test.py','debug.pdb','app.mk',
                     '.env.local','env.local','_internal/ai_cad/steering_wheel/workflows/raw.json',
                     '_internal/ai_cad/cad_native/README.md']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify_release_files(files + [name])
        with self.assertRaises(ValueError):
            verify_release_files(files[1:])

    def test_offline_manual_matches_all_paired_sections(self):
        from tools.user_manual import sections, write_manual
        from pypdf import PdfReader
        source = Path(__file__).resolve().parents[1] / 'clients/PACKAGE_README.md'
        text = source.read_text(encoding='utf-8')
        self.assertIn('(AI_CAD_User_Guide.pdf)', text)
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / 'guide.pdf'
            label = 'AI_CAD_v0.2.40_20261212'
            write_manual(source, pdf, label)
            pages = PdfReader(pdf).pages
            self.assertEqual(len(pages), 6)
            for page, (titles, rows) in zip(pages, sections(text)):
                content = ''.join(page.extract_text().split())
                self.assertIn(label, content)
                for part in [*titles, *(s for row in rows for pair in row for s in pair)]:
                    self.assertIn(''.join(part.split()), content)

    def test_missing_translation_stops_publication(self):
        from tools.user_manual import sections
        source = Path(__file__).resolve().parents[1] / 'clients/PACKAGE_README.md'
        with self.assertRaises(ValueError):
            sections(source.read_text(encoding='utf-8').strip().rsplit('\n\n', 1)[0])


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
            self.assertEqual(sleep.call_count,2)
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
                self.assertEqual(rename.call_count,3)
                self.assertEqual([item.args[0] for item in sleep.call_args_list],[2,10])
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
            def invoke(command,**kwargs):
                if 'PyInstaller' in command:
                    dist=Path(command[command.index('--distpath')+1])/'ai-cad'
                    dist.mkdir(parents=True)
                    (dist/'ai-cad.exe').write_bytes(b'fixture')
                else:
                    raise subprocess.CalledProcessError(1,command)
            with patch.object(sys,'argv',['builder','--output',str(output),'--zip']),patch.object(builder.subprocess,'run',side_effect=invoke):
                with self.assertRaises(subprocess.CalledProcessError):builder.main()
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
            builder.deploy_workflows(root,target)
            from ai_cad.server import load_workflows
            deployed=load_workflows(target/'config/workflows.json')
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
