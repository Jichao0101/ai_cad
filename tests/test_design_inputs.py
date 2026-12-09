"""输入隔离测量契约；不以数值替身证明CATIA复制行为。"""
import unittest
from unittest.mock import Mock, patch
from ai_cad.steering_wheel import design_inputs


class DesignInputTests(unittest.TestCase):
    def test_curve_direction_reversal_preserves_geometry(self):
        original = {'family': 'curve', 'positions_mm': [0,0,0, 0,5,0, 0,10,0], 'size': 10}
        reverse = {**original, 'positions_mm': [0,10,0, 0,5,0, 0,0,0]}
        self.assertEqual(design_inputs._compare(original, reverse), 0)

    def test_location_scale_or_family_change_rejected(self):
        original = {'family': 'surface', 'positions_mm': [1,2,3], 'size': 0.05}
        for changes in ({'positions_mm': [1,2,4]}, {'size': 50000}, {'family': 'curve'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                design_inputs._compare(original, {**original, **changes})

    def test_invalid_bindings_rejected_before_document_access(self):
        for objects in ({}, [], {'': []}):
            with self.assertRaisesRegex(ValueError, 'bindings'):
                design_inputs.create(None, None, objects, {})

    def test_wrong_role_family_rejected_before_copy_or_container_creation(self):
        source=Mock(FullName='source.CATPart');target=Mock(FullName='target.CATPart')
        part=target.Part
        part.HybridBodies.Count=0;part.AxisSystems.Count=0;part.Bodies.Count=1
        part.MainBody.Shapes.Count=0;part.MainBody.Sketches.Count=0;part.MainBody.HybridBodies=None
        with patch.object(design_inputs,'resolve_object'),patch.object(design_inputs,'_measure',return_value={'family':'point'}):
            with self.assertRaisesRegex(design_inputs.InputSelectionError,'需要曲面') as caught:
                design_inputs.create({'source':source},target,{'A面':{'source':'source','object_path':[{}]}},{'A面':'surface'})
        self.assertEqual(caught.exception.role,'A面')
        part.HybridBodies.Add.assert_not_called()
        source.Selection.Copy.assert_not_called()

    def test_missing_family_rejected_before_document_access(self):
        with self.assertRaisesRegex(ValueError,'Every input'):
            design_inputs.create(None,None,{'A面':[{}]}, {})

    def test_all_sources_are_checked_before_any_copy(self):
        first=Mock(FullName='first.CATPart');second=Mock(FullName='second.CATPart')
        target=Mock(FullName='target.CATPart');part=target.Part
        part.HybridBodies.Count=0;part.AxisSystems.Count=0;part.Bodies.Count=1
        part.MainBody.Shapes.Count=0;part.MainBody.Sketches.Count=0;part.MainBody.HybridBodies=None
        objects={'A':{'source':'a','object_path':[{}]},'axis':{'source':'b','object_path':[{}]}}
        with patch.object(design_inputs,'resolve_object'), patch.object(design_inputs,'_measure',side_effect=[{'family':'surface'},{'family':'point'}]):
            with self.assertRaisesRegex(design_inputs.InputSelectionError,'需要曲线'):
                design_inputs.create({'a':first,'b':second},target,objects,{'A':'surface','axis':'curve'})
        part.HybridBodies.Add.assert_not_called()
        first.Selection.Copy.assert_not_called();second.Selection.Copy.assert_not_called()

    def test_partial_source_open_failure_closes_owned_document(self):
        from pathlib import Path
        from ai_cad.steering_wheel import cad_execution
        app=Mock();first=Mock()
        app.Documents.NewFrom.side_effect=[first,RuntimeError('second source failed')]
        inputs={k:{'file':k+'.CATPart','input_manifest':{'objects':{'shape':[]}}} for k in ('a','b')}
        parameters={'bindings':{k:{'source':k,'binding':'shape'} for k in inputs},'expected_families':{'a':'surface','b':'curve'}}
        with patch.object(cad_execution.cad_session,'connect',return_value=app):
            with self.assertRaisesRegex(RuntimeError,'second source failed'):
                cad_execution.execute(Path.cwd(),{'operation':'design_inputs'},parameters,inputs,Path.cwd()/'output')
        first.Close.assert_called_once();app.Documents.Add.assert_not_called()
        app.Documents.Open.assert_not_called()



if __name__ == '__main__':
    unittest.main()
