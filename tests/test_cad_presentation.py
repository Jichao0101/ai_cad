"""基准Part展示不得要求实体体积；实体测量错误仍向调用者传播。"""
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ai_cad.steering_wheel import cad_execution


class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.path = Path('presentation.CATPart').resolve()
        self.doc = Mock()
        self.doc.FullName = str(self.path)
        self.doc.Part.IsUpToDate.return_value = True
        self.doc.Name = self.path.name
        self.doc.Saved = True
        self.app = Mock()
        self.app.Documents.Count = 0
        self.app.Documents.Open.return_value = self.doc

    def test_datum_without_solid_is_opened_and_reframed_without_volume(self):
        self.doc.Part.MainBody.Shapes.Count = 0
        with patch.object(cad_execution.cad_session, 'connect', return_value=self.app):
            result = cad_execution.present(self.path)
        self.doc.GetWorkbench.assert_not_called()
        self.doc.Activate.assert_called_once()
        self.app.ActiveWindow.ActiveViewer.Reframe.assert_called_once()
        self.assertNotIn('volume_mm3', result)
        self.doc.Save.assert_not_called()

    def test_reuse_only_the_exact_saved_document(self):
        self.app.Documents.Count = 1
        self.app.Documents.Item.return_value = self.doc
        self.doc.Part.MainBody.Shapes.Count = 0
        with patch.object(cad_execution.cad_session, 'connect', return_value=self.app):
            cad_execution.present(self.path)
            self.doc.Saved = False
            with self.assertRaisesRegex(ValueError,'未保存'):
                cad_execution.present(self.path)
            self.doc.FullName = str(self.path.parent/'other'/self.path.name)
            with self.assertRaisesRegex(ValueError,'同名'):
                cad_execution.present(self.path)
        self.app.Documents.Open.assert_not_called()
        self.doc.Activate.assert_called_once()
        self.doc.Close.assert_not_called()
        self.doc.Save.assert_not_called()

    def test_solid_retains_measurements_and_does_not_hide_errors(self):
        self.doc.Part.MainBody.Shapes.Count = 1
        measured = self.doc.GetWorkbench.return_value.GetMeasurable.return_value
        measured.Volume, measured.Area = 2e-6, 3e-4
        with patch.object(cad_execution.cad_session, 'connect', return_value=self.app):
            result = cad_execution.present(self.path)
            self.assertAlmostEqual(result['volume_mm3'], 2000)
            self.assertAlmostEqual(result['area_mm2'], 300)
            self.doc.GetWorkbench.side_effect = RuntimeError('measurement failed')
            with self.assertRaisesRegex(RuntimeError, 'measurement failed'):
                cad_execution.present(self.path)


if __name__ == '__main__':
    unittest.main()
