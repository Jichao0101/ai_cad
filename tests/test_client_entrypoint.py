"""任意cwd下解析五个真实子命令；不启动CAD/服务/GUI/模型请求。"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from clients import entrypoint


class EntryPointTests(unittest.TestCase):
    def test_all_commands_from_unrelated_directory(self):
        script=Path(__file__).resolve().parents[1]/'clients/entrypoint.py'
        with tempfile.TemporaryDirectory(prefix='AI CAD 启动 ') as directory:
            for command in ('setup','service','panel','model','cli','configure','launch'):
                with self.subTest(command=command):
                    result=subprocess.run([sys.executable,"-X","utf8",str(script),command,'--help'],
                        cwd=directory,capture_output=True,encoding='utf-8',timeout=15)
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertIn('usage:',result.stdout)
    def test_dispatch_preserves_arguments_exit_code_and_restores_argv(self):
        original=['ai-cad','cli','--connection','路径 有空格.json','capabilities']
        def run():
            self.assertEqual(sys.argv[1:],original[2:])
            return 7
        with patch.object(sys,'argv',original), patch('clients.cli.main',side_effect=run):
            self.assertEqual(entrypoint.main(),7)
            self.assertIs(sys.argv,original)


if __name__=='__main__':
    unittest.main()
