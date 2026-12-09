import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ai_cad import input_catalog
from ai_cad.application import Application, BusyError


def collection(*items):
    return SimpleNamespace(Count=len(items), Item=lambda index: items[index-1])


class CatalogTests(unittest.TestCase):
    def test_nested_paths_and_duplicate_names(self):
        group = SimpleNamespace(Name='输入', HybridShapes=collection(
            SimpleNamespace(Name='A面'), SimpleNamespace(Name='重复'), SimpleNamespace(Name='重复')))
        part = SimpleNamespace(HybridBodies=collection(group))
        entries, issues = input_catalog.objects(part)
        self.assertEqual(entries[0]['object_path'], [
            {'collection': 'HybridBodies', 'name': '输入'}, {'collection': 'HybridShapes', 'name': 'A面'}])
        self.assertEqual(len(entries), 1)
        self.assertEqual(len(issues), 1)

    def test_open_user_document_is_preserved_and_only_owned_document_closes(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = [Path(folder)/name for name in ('a.CATPart', 'b.CATPart')]
            a.write_bytes(b'a'); b.write_bytes(b'b')
            user = SimpleNamespace(FullName=str(a), Saved=True, Part=SimpleNamespace(), Close=Mock())
            owned = SimpleNamespace(FullName=str(b), Saved=True, Part=SimpleNamespace(), Close=Mock())
            docs = collection(user); docs.Open = Mock(return_value=owned)
            result = input_catalog.inspect(SimpleNamespace(Documents=docs), [str(a), str(b)])
            self.assertEqual(len(result['sources']), 2)
            user.Close.assert_not_called(); owned.Close.assert_called_once()
            docs.Open.assert_called_once_with(str(b))
            self.assertEqual(a.read_bytes(), b'a'); self.assertEqual(b.read_bytes(), b'b')

    def test_unsaved_user_document_is_rejected_without_closing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'a.CATPart'; path.write_bytes(b'a')
            user = SimpleNamespace(FullName=str(path), Saved=False, Close=Mock())
            with self.assertRaisesRegex(ValueError, '先保存'):
                input_catalog.inspect(SimpleNamespace(Documents=collection(user)), [str(path)])
            user.Close.assert_not_called()

    def test_service_uses_serial_worker_and_releases_busy_on_error(self):
        with tempfile.TemporaryDirectory() as folder:
            definition = json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_basis_flow.json').read_text(encoding='utf-8'))
            contexts = []
            app = Application(Path(folder)/'service', {'basis': definition},
                              connector_factory=lambda binding: lambda: object(), worker_context=contexts.append)
            self.addCleanup(app.close)
            path = Path(folder)/'a.CATPart'; path.write_bytes(b'a')
            request = {'workflow': 'basis', 'files': [str(path)], 'binding': {'pid': 1}}
            app.active = 'modeling'
            with self.assertRaises(BusyError): app.input_catalog(request)
            app.active = None
            def fail(*args):
                self.assertEqual(app.active, 'input-catalog')
                raise ValueError('read failed')
            with patch('ai_cad.input_catalog.inspect', side_effect=fail):
                with self.assertRaisesRegex(ValueError, 'read failed'): app.input_catalog(request)
            self.assertIsNone(app.active)
            self.assertEqual(contexts, [True, False])


if __name__ == '__main__':
    unittest.main()
