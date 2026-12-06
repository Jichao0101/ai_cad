"""保存无效不得让内存测量成为已完成工序的证据。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ai_cad.steering_wheel import cad_execution


class CadPersistenceTests(unittest.TestCase):
    def run_step(self, save_effect):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder / 'source.CATPart'
            source.write_bytes(b'upstream')
            output = folder / 'output.CATPart'
            doc = Mock()
            doc.FullName = str(output)
            doc.Saved = True
            doc.Save.side_effect = lambda: save_effect(output)
            app = Mock()
            app.Documents.Open.return_value = doc
            with patch.object(cad_execution.cad_session, 'connect', return_value=app), patch.object(
                cad_execution.reference_rim, 'create', return_value={'volume_mm3': 42}
            ) as create:
                try:
                    result = cad_execution.execute(folder, {'operation': 'reference_rim'}, {},
                                                   {'source': {'file': source.name}}, output)
                    self.assertEqual(result, (output, {'volume_mm3': 42}))
                finally:
                    doc.Save.assert_called_once()
                    doc.SaveAs.assert_not_called()
                    doc.Close.assert_called_once()
                    create.assert_called_once_with(doc)
                    self.assertEqual(source.read_bytes(), b'upstream')

    def test_save_returning_without_writing_is_a_technical_error(self):
        with self.assertRaisesRegex(RuntimeError, 'did not persist new features'):
            self.run_step(lambda output: None)

    def test_changed_file_allows_existing_result_contract(self):
        self.run_step(lambda output: output.write_bytes(b'upstream plus new features'))

    def test_save_exception_is_preserved_without_retry(self):
        def fail(output):
            raise OSError('save denied')
        with self.assertRaisesRegex(OSError, 'save denied'):
            self.run_step(fail)

    def test_spoke_assembly_cannot_complete_with_unchanged_saved_file(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory);source=folder/'source.CATPart';source.write_bytes(b'upstream')
            output=folder/'assembly.CATPart';doc=Mock();doc.FullName=str(output)
            doc.Part.IsUpToDate.return_value=True
            measured=doc.GetWorkbench.return_value.GetMeasurable.return_value
            measured.Volume=1.;measured.Area=2.
            app=Mock();app.Documents.Open.return_value=doc
            with patch.object(cad_execution.cad_session,'connect',return_value=app), patch.object(
                    cad_execution.reference_spoke,'assemble_spokes'), patch.object(
                    cad_execution.publications,'prepare_display'):
                with self.assertRaisesRegex(RuntimeError,'did not persist new features'):
                    cad_execution.execute(folder,{'operation':'reference_spoke_assembly'}, {},
                                          {'source':{'file':source.name}},output)
            doc.Save.assert_called_once();doc.Close.assert_called_once();doc.SaveAs.assert_not_called()
