import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from ai_cad import native_bridge


class NativeBridgeTests(unittest.TestCase):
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

        def configure(code, language, function, values):
            self.values = values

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

    def test_unicode_parameters_are_arguments_not_script_text(self):
        self.app.StartCommand.side_effect = lambda command: self.report()
        alias = 'A面" : injected'
        native_bridge.create_section_offset(self.document, self.root/'request',
                                            sketch='Section', source=alias, axis='Axis', offset_mm=-6.2)
        code = self.app.SystemService.Evaluate.call_args.args[0]
        self.assertNotIn(alias, code)
        self.assertEqual(self.values[3], alias)
        self.app.StartCommand.assert_called_once_with('AI CAD create section offset')

    def test_argument_roundtrip_failure_prevents_command(self):
        self.app.SystemService.Environ.side_effect = lambda key: 'corrupted'
        with self.assertRaisesRegex(RuntimeError, 'round-trip'):
            native_bridge.read_offsets(self.document, self.root/'request')
        self.app.StartCommand.assert_not_called()

    def test_failed_native_result_is_not_replayed(self):
        self.app.StartCommand.side_effect = lambda command: self.report(False)
        with self.assertRaises(ValueError):
            native_bridge.read_offsets(self.document, self.root/'request')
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
