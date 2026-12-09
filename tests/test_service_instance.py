"""实际Windows内核互斥验收；不启动CATIA或提交CAD任务。"""
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch
from pathlib import Path
from ai_cad.application import BusyError
from ai_cad.server import _service_instance


@unittest.skipUnless(sys.platform == 'win32', 'Windows service contract')
class ServiceInstanceTests(unittest.TestCase):
    def setUp(self):
        import win32event
        self.mutex_name = 'Local\\AI_CAD_Test_' + uuid.uuid4().hex
        original = win32event.CreateMutex
        guard = patch.object(win32event, 'CreateMutex', side_effect=lambda security, owner, name:
                             original(security, owner, self.mutex_name))
        guard.start()
        self.addCleanup(guard.stop)
        # 子进程采用同一专用内核名称，生产服务可以继续运行。
        self.prefix = ('import win32event; original=win32event.CreateMutex; '
                       'win32event.CreateMutex=lambda security,owner,name: original(security,owner,'
                       + repr(self.mutex_name) + '); ')

    def test_second_process_rejected_before_workspace_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory) / 'second-service'
            with _service_instance():
                result = subprocess.run([sys.executable, '-c', self.prefix +
                    'import runpy; runpy.run_module("ai_cad.server",run_name="__main__")',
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

    def test_rim_readback_rejected_before_task_read_or_cad_access(self):
        script = Path(__file__).parent/'cad/verify_rim_guides_readback.py'
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory)/'report.json'
            with _service_instance():
                result = subprocess.run([sys.executable, '-c', self.prefix +
                    'import runpy; runpy.run_path('+repr(str(script))+',run_name="__main__")',
                    '--task-directory', str(Path(directory)/'missing-task'),
                    '--report', str(report)], capture_output=True, text=True, timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('already running', result.stderr)
            self.assertNotIn('FileNotFoundError', result.stderr)
            self.assertFalse(report.exists())

    def test_process_exit_releases_instance(self):
        script = self.prefix + ('import os; from ai_cad.server import _service_instance; '
                  'guard=_service_instance(); guard.__enter__(); os._exit(0)')
        result = subprocess.run([sys.executable, '-c', script],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        with _service_instance():
            pass


if __name__ == '__main__':
    unittest.main()
