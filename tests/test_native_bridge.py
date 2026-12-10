import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from ai_cad import native_bridge


class NativeBridgeTests(unittest.TestCase):
    def test_surface_setting_requires_target_readback(self):
        row = {'record': 'surface_offset', 'feature': {'alias': 'Offset'}, 'offset_type': 0}
        with patch.object(native_bridge, '_invoke', return_value=[row]) as invoke:
            native_bridge.set_surface_offset(None, 'unused', target='Offset', field='constant')
            self.assertEqual(invoke.call_args.args[2], 'AI CAD set surface offset')
        with patch.object(native_bridge, '_invoke', return_value=[dict(row, offset_type=-1)]):
            with self.assertRaisesRegex(ValueError, 'read back'):
                native_bridge.set_surface_offset(None, 'unused', target='Offset', field='constant')
        with patch.object(native_bridge, '_invoke') as invoke:
            for args in [dict(target='', field='constant'), dict(target='Offset', field='auto'),
                         dict(target='Offset', field='deviation_native', deviation_native=float('nan'))]:
                with self.assertRaises(ValueError):
                    native_bridge.set_surface_offset(None, 'unused', **args)
            invoke.assert_not_called()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / 'target.CATPart'
        self.path.write_bytes(b'fixture')
        self.document = MagicMock()
        self.document.FullName = str(self.path)
        self.app = MagicMock()
        self.app.ActiveDocument = self.document
        self.values = ()
        self.require_addin = native_bridge._require_client_addin
        addin = patch.object(native_bridge, '_require_client_addin')
        self.addin_check = addin.start()
        self.addCleanup(addin.stop)

        def configure(code, language, function, values):
            self.values = values
            return values

        keys = ('AI_CAD_NATIVE_DOCUMENT', 'AI_CAD_NATIVE_REPORT', 'AI_CAD_OFFSET_SKETCH',
                'AI_CAD_OFFSET_SOURCE', 'AI_CAD_OFFSET_AXIS', 'AI_CAD_OFFSET_MM')
        self.app.SystemService.Evaluate.side_effect = configure
        self.app.SystemService.Environ.side_effect = lambda key: self.values[keys.index(key)]
        for name, value in [('connect', self.app), ('application_processes', [123])]:
            mock = patch('ai_cad.native_bridge.cad_session.' + name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def report(self, complete=True):
        rows = [{'record': 'host', 'pid': 123},
                {'record': 'completion', 'complete': complete, 'offset_count': 0}]
        Path(self.values[1]).write_text('\n'.join(json.dumps(row) for row in rows))

    def test_missing_addin_rejected_before_host_configuration_or_command(self):
        self.addin_check.side_effect=RuntimeError('AI CAD client add-in is not loaded')
        with self.assertRaisesRegex(RuntimeError,'not loaded') as caught:
            native_bridge.read_offsets(self.document,self.root/'request')
        self.assertFalse(hasattr(caught.exception,'cad_native_command'))
        self.document.Activate.assert_not_called()
        self.app.SystemService.Evaluate.assert_not_called()
        self.app.StartCommand.assert_not_called()
        self.assertFalse((self.root/'request').exists())

    def test_loaded_module_check_closes_process_handle_on_success_and_failure(self):
        import win32api,win32process
        for name in ('D:/Plugin/AiCadClient.dll','D:/catia/kernel.dll'):
            with self.subTest(name=name), patch.object(win32api,'OpenProcess') as opened, \
                 patch.object(win32process,'EnumProcessModules',return_value=[12]), \
                 patch.object(win32process,'GetModuleFileNameEx',return_value=name):
                if 'AiCadClient' in name:self.require_addin(123)
                else:
                    with self.assertRaisesRegex(RuntimeError,'CATEnv'):self.require_addin(123)
                opened.return_value.Close.assert_called_once()
        with patch.object(win32api,'OpenProcess') as opened, \
             patch.object(win32process,'EnumProcessModules',side_effect=OSError('query denied')):
            with self.assertRaisesRegex(OSError,'query denied'):self.require_addin(123)
            opened.return_value.Close.assert_called_once()

    def test_unicode_parameters_are_arguments_not_script_text(self):
        alias = 'A面" : injected'
        def report(command):
            rows = [{'record': 'host', 'pid': 123},
                    {'record': 'offset', 'sketch': {'alias': 'Section'},
                     'reference': {'alias': alias}, 'geometry': {'type': 'OffsetGeometrySet'},
                     'external_operation_mode': 1, 'propagation_type': 0, 'corner_type': 1,
                     'internal_value': -0.0062},
                    {'record': 'completion', 'complete': True, 'offset_count': 1}]
            Path(self.values[1]).write_text('\n'.join(json.dumps(row) for row in rows))
        self.app.StartCommand.side_effect = report
        native_bridge.create_section_offset(self.document, self.root/'request',
                                            sketch='Section', source=alias, axis='Axis', offset_mm=-6.2)
        code = self.app.SystemService.Evaluate.call_args.args[0]
        self.assertNotIn(alias, code)
        self.assertEqual(self.values[3], alias)
        self.app.StartCommand.assert_called_once_with('AI CAD create section offset')

    def test_complete_empty_report_is_not_creation_success(self):
        self.app.StartCommand.side_effect = lambda command: self.report()
        with self.assertRaisesRegex(ValueError, 'exactly one target'):
            native_bridge.create_section_offset(self.document, self.root/'empty',
                                                sketch='Section', source='A面', axis='Axis', offset_mm=-6.2)

    def test_wrong_reference_mode_and_units_are_rejected(self):
        offset = {'record': 'offset', 'sketch': {'alias': 'Section'},
                  'reference': {'alias': 'A面'}, 'geometry': {'type': 'OffsetGeometrySet'},
                  'external_operation_mode': 1, 'propagation_type': 0, 'corner_type': 1,
                  'internal_value': -0.0062}
        for field, wrong in [('reference', {'alias': 'Other'}),
                             ('external_operation_mode', 2), ('internal_value', -6.2)]:
            with self.subTest(field=field), patch.object(native_bridge, '_invoke',
                    return_value=[dict(offset, **{field: wrong})]):
                with self.assertRaisesRegex(ValueError, 'does not match'):
                    native_bridge.create_section_offset(self.document, self.root/field,
                                                        sketch='Section', source='A面', axis='Axis', offset_mm=-6.2)

    def test_argument_roundtrip_failure_prevents_command(self):
        self.app.SystemService.Evaluate.side_effect = lambda *args: ('corrupted',)
        with self.assertRaisesRegex(RuntimeError, 'round-trip'):
            native_bridge.read_offsets(self.document, self.root/'request')
        self.app.StartCommand.assert_not_called()

    def test_failed_native_result_is_not_replayed(self):
        self.app.StartCommand.side_effect = lambda command: self.report(False)
        with self.assertRaises(ValueError) as caught:
            native_bridge.read_offsets(self.document, self.root/'request')
        self.assertEqual(caught.exception.cad_native_command['status'],'unresolved')
        self.app.StartCommand.assert_called_once()
        with self.assertRaises(FileExistsError):
            native_bridge.read_offsets(self.document, self.root/'request')
        self.app.StartCommand.assert_called_once()

    def test_wrong_document_prevents_dispatch(self):
        self.app.ActiveDocument.FullName = str(self.root/'other.CATPart')
        # Separate target from the active-document mock.
        target = MagicMock()
        target.FullName = str(self.path)
        with self.assertRaisesRegex(ValueError, 'not active'):
            native_bridge.read_offsets(target, self.root/'request')
        self.app.StartCommand.assert_not_called()

    def test_internal_offset_requires_projected_reference_and_native_type(self):
        row = {'record': 'offset', 'sketch': {'alias': 'Section12'},
               'reference': {'alias': 'Curve_Projection'}, 'geometry': {'type': '2DOffsetCurve'},
               'corner_type': 1, 'internal_value': -0.0062}
        arguments = dict(sketch='Section12', source='Curve', axis='Axis', offset_mm=-6.2)
        with patch.object(native_bridge, '_invoke', return_value=[row]) as invoke:
            native_bridge.create_internal_section_offset(self.document, self.root/'internal', **arguments)
            self.assertEqual(invoke.call_args.args[2], 'AI CAD create internal section offset')
        for change in ({'reference': {'alias': 'Other_Projection'}},
                       {'geometry': {'type': 'OffsetGeometrySet'}},
                       {'internal_value': -6.2}, {'external_operation_mode': 2}):
            with self.subTest(change=change), patch.object(native_bridge, '_invoke', return_value=[dict(row, **change)]):
                with self.assertRaises(ValueError):
                    native_bridge.create_internal_section_offset(self.document, self.root/'rejected', **arguments)

    def test_positioning_uses_its_own_arguments_without_creating_offset(self):
        def report(command):
            rows=[{'record':'host','pid':123},{'record':'sketch_position','plane':'YZ'},
                  {'record':'completion','complete':True,'offset_count':0}]
            Path(self.values[1]).write_text('\n'.join(json.dumps(row) for row in rows))
        self.app.StartCommand.side_effect=report
        native_bridge.position_sketch(self.document,self.root/'position',sketch='中间段草绘图',axis='本次轴系',plane='YZ')
        self.assertEqual(self.values[2:],('中间段草绘图','本次轴系','YZ'))
        self.app.StartCommand.assert_called_once_with('AI CAD position sketch')
        code=self.app.SystemService.Evaluate.call_args.args[0]
        self.assertIn('AI_CAD_POSITION_PLANE',code)
        self.assertNotIn('AI_CAD_OFFSET_MM',code)

    def test_positioning_rejects_missing_or_wrong_completion_evidence(self):
        for rows in ([],[{'record':'sketch_position','plane':'XY'}]):
            with patch.object(native_bridge,'_invoke',return_value=rows), self.assertRaisesRegex(ValueError,'requested plane'):
                native_bridge.position_sketch(self.document,self.root/'invalid',sketch='Sketch',axis='Axis',plane='YZ')

    def test_unsupported_plane_never_dispatches(self):
        with self.assertRaises(ValueError):
            native_bridge.position_sketch(self.document,self.root/'invalid',sketch='Sketch',axis='Axis',plane='arbitrary')
        self.app.StartCommand.assert_not_called()
