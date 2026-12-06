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
