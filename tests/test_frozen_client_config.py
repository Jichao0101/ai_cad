"""独立CATEnv客户端路径配置；不启动宿主，不证明DLL构建。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from clients.caa import configure


class FrozenClientConfigTests(unittest.TestCase):
    def test_explicit_client_and_host_paths_preserve_base_environment(self):
        with tempfile.TemporaryDirectory(prefix='AI CAD 配置 ') as directory:
            root=Path(directory);runtime=root/'runtime';runtime.mkdir()
            settings=root/'standard settings';settings.mkdir()
            (settings/'License.CATSettings').write_bytes(b'fixture')
            client=root/'AI CAD.exe';client.write_bytes(b'fixture')
            catia=root/'CATIA';bin=catia/'code/bin';bin.mkdir(parents=True)
            (bin/'CATSTART.exe').write_bytes(b'fixture')
            connection=root/'connection.json';connection.write_text('{}')
            base=root/'base.txt';base.write_text('PATH=original-bin\nCATDLLPath=original-dll\nAI_CAD_PYTHON=old-python\nAI_CAD_PANEL=old-script\n',encoding='utf-8')
            output=root/'host'
            argv=['configure','--client',str(client),'--catia',str(catia),
                  '--runtime',str(runtime),'--installation',str(connection),'--base-env',str(base),
                  '--settings-source',str(settings),'--output',str(output)]
            with patch('sys.argv',argv),patch('builtins.print'):
                configure.main()
            env=(output/'AICAD.txt').read_text(encoding='utf-8')
            self.assertIn('AI_CAD_CLIENT='+str(client.resolve()),env)
            self.assertIn('AI_CAD_INSTALLATION='+str(connection.resolve()),env)
            self.assertNotIn('AI_CAD_CONNECTION=',env)
            self.assertIn(';original-bin',env);self.assertIn(';original-dll',env)
            self.assertNotIn('AI_CAD_PYTHON=',env);self.assertNotIn('AI_CAD_PANEL=',env)
            self.assertEqual((output/'settings/License.CATSettings').read_bytes(),b'fixture')
            self.assertIn(str((bin/'CATSTART.exe').resolve()),(output/'launch.cmd').read_text(encoding='utf-8'))


if __name__=='__main__':unittest.main()
