"""实际Windows内核互斥验收；不启动CATIA或提交CAD任务。"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from ai_cad.application import BusyError
from ai_cad.server import _service_instance


@unittest.skipUnless(sys.platform == 'win32', 'Windows service contract')
class ServiceInstanceTests(unittest.TestCase):
    def test_second_process_rejected_before_workspace_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / 'second-service'
            with _service_instance():
                result = subprocess.run([sys.executable, '-m', 'ai_cad.server',
                    '--config', str(Path(directory) / 'missing-config.json'),
                    '--workspace', str(workspace)], capture_output=True, text=True, timeout=15)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('already running', result.stderr)
                self.assertFalse(workspace.exists())
                with self.assertRaises(BusyError):
                    with _service_instance():
                        self.fail('Second owner accepted')
            # 原服务释放后可重新取得，不留下锁文件或永久占位。
            with _service_instance():
                pass

    def test_process_exit_releases_instance(self):
        script = ('import os; from ai_cad.server import _service_instance; '
                  'guard=_service_instance(); guard.__enter__(); os._exit(0)')
        result = subprocess.run([sys.executable, '-c', script],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        with _service_instance():
            pass


if __name__ == '__main__':
    unittest.main()
