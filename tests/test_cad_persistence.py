"""保存无效不得让内存测量成为已完成工序的证据。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ai_cad.steering_wheel import cad_execution
from ai_cad.steering_wheel import reference_baffle


class CadPersistenceTests(unittest.TestCase):
    def test_q06_measures_geometry_independently_of_requested_thickness(self):
        # 轴向沿X，避免实现误把全局Z或请求参数当几何测量。
        def plane(x):
            return Mock(GeometryName=7, plane=[x,0,0,0,1,0,0,0,1])
        geometric = {'辐板中性面':plane(7.2),'辐板关联XY基面':plane(0),
                     'lower':plane(3),'upper':plane(11.4),'extra':plane(9)}
        doc=Mock();support=doc.Part.HybridBodies.Item.return_value.HybridBodies.Item.return_value
        support.HybridShapes.Item.side_effect=lambda name:name
        doc.Part.CreateReferenceFromObject.side_effect=lambda feature:feature
        doc.GetWorkbench.return_value.GetMeasurable.side_effect=lambda reference:geometric[reference]
        selected=['lower','upper'];doc.Selection.Count2=2
        doc.Selection.Item2.side_effect=lambda i:Mock(Reference=selected[i-1])
        with patch.object(reference_baffle,'_values',side_effect=lambda obj,method,count:obj.plane):
            result=reference_baffle.measure_thickness(doc,Mock(),{'thickness_mm':8.4,'bottom_reserved_thickness_mm':3})
            self.assertAlmostEqual(result['cap_separation_mm'],8.4)
            self.assertAlmostEqual(result['neutral_to_base_mm'],7.2)
            self.assertTrue(result['technical_consistency'])
            result=reference_baffle.measure_thickness(doc,Mock(),{'thickness_mm':9,'bottom_reserved_thickness_mm':3})
            self.assertAlmostEqual(result['cap_separation_mm'],8.4)
            self.assertFalse(result['technical_consistency'])
            selected.append('extra');doc.Selection.Count2=3
            with self.assertRaisesRegex(ValueError,'exactly two'):
                reference_baffle.measure_thickness(doc,Mock(),{'thickness_mm':8.4,'bottom_reserved_thickness_mm':3})
        doc.Selection.Clear.assert_called()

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
