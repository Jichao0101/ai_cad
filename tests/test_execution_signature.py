import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_cad.steering_wheel import runtime


class ExecutionSignatureTests(unittest.TestCase):
    def test_fixed_profile_data_changes_invalidate_execution_signature(self):
        with tempfile.TemporaryDirectory() as temporary:
            package = Path(temporary)/'ai_cad'
            module = package/'steering_wheel/runtime.py'
            module.parent.mkdir(parents=True)
            module.write_text('# fixture', encoding='utf-8')
            definition = module.with_name('section_pair_profiles.json')
            definition.write_text('{"width":13}', encoding='utf-8')
            with patch.object(runtime, '__file__', str(module)):
                before = runtime.execution_signature()
                definition.write_text('{"width":14}', encoding='utf-8')
                self.assertNotEqual(before, runtime.execution_signature())
                definition.write_text('{"width":13}', encoding='utf-8')
                self.assertEqual(before, runtime.execution_signature())
                module.with_name('README.md').write_text('Documentation only', encoding='utf-8')
                self.assertEqual(before, runtime.execution_signature())


    def test_frozen_signature_survives_relocation_but_rejects_changed_binary(self):
        with tempfile.TemporaryDirectory(prefix='冻结 版本 ') as temporary:
            root=Path(temporary)/'first';root.mkdir()
            executable=root/'AI-CAD.exe';executable.write_bytes(b'code-v1')
            data=root/'profile.json';data.write_bytes(b'fixed geometry')
            manifest={'schema_version':1,'files':{p.name:runtime.digest(p) for p in (executable,data)}}
            (root/'execution-manifest.json').write_text(json.dumps(manifest))
            with patch.object(sys,'frozen',True,create=True),patch.object(sys,'executable',str(executable)):
                initial=runtime.execution_signature()
            relocated=Path(temporary)/'different location';shutil.copytree(root,relocated)
            with patch.object(sys,'frozen',True,create=True),patch.object(sys,'executable',str(relocated/executable.name)):
                self.assertEqual(initial,runtime.execution_signature())
                (relocated/executable.name).write_bytes(b'code-v2')
                with self.assertRaisesRegex(ValueError,'changed'):
                    runtime.execution_signature()
                manifest['files'][executable.name]=runtime.digest(relocated/executable.name)
                (relocated/'execution-manifest.json').write_text(json.dumps(manifest))
                self.assertNotEqual(initial,runtime.execution_signature())

    def test_frozen_manifest_is_required_and_cannot_escape_package(self):
        with tempfile.TemporaryDirectory() as temporary:
            executable=Path(temporary)/'AI-CAD.exe';executable.write_bytes(b'fixture')
            with patch.object(sys,'frozen',True,create=True),patch.object(sys,'executable',str(executable)):
                with self.assertRaises(FileNotFoundError):runtime.execution_signature()
                manifest={'schema_version':1,'files':{executable.name:runtime.digest(executable),'../outside':'0'*64}}
                executable.with_name('execution-manifest.json').write_text(json.dumps(manifest))
                with self.assertRaisesRegex(ValueError,'Invalid frozen'):
                    runtime.execution_signature()
