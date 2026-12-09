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
    def test_surface_edges_use_current_geometry_and_return_no_com_objects(self):
        feature, reference = object(), object()
        edge = SimpleNamespace(Length=42.5)
        spa = SimpleNamespace(GetMeasurable=lambda ref: edge if ref is reference else SimpleNamespace(GeometryName=6))
        doc = SimpleNamespace(Part=SimpleNamespace(CreateReferenceFromObject=lambda obj: obj),
                              GetWorkbench=lambda name: spa)
        positions = [1, 2, 3, 4, 5, 6, 7, 8, 9]
        with patch('ai_cad.steering_wheel.inputs.resolve_object', return_value=feature), \
             patch('ai_cad.steering_wheel.rim_guides._topology', return_value=[reference]), \
             patch('ai_cad.steering_wheel.rim_guides._values', return_value=positions):
            result = input_catalog.surface_edges(doc, [])
            self.assertEqual(json.loads(json.dumps(result)), [
                {'candidate_id': '0', 'length_mm': 42.5, 'samples_mm': positions}])
            edge.Length = float('nan')
            with self.assertRaisesRegex(ValueError, '无效边长度'):
                input_catalog.surface_edges(doc, [])

    def test_surface_snapshot_rejects_changed_file_and_preserves_user_document(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'a.CATPart'; path.write_bytes(b'a')
            tree = [{'collection': 'HybridBodies', 'name': 'Inputs'},
                    {'collection': 'HybridShapes', 'name': 'A'}]
            part = SimpleNamespace(HybridBodies=collection(SimpleNamespace(
                Name='Inputs', HybridShapes=collection(SimpleNamespace(Name='A')))))
            doc = SimpleNamespace(FullName=str(path), Saved=True, Part=part, Close=Mock())
            app = SimpleNamespace(Documents=collection(doc))
            selection = {'source': 'source_0', 'sha256': input_catalog.digest(path), 'object_path': tree}
            with patch('ai_cad.input_catalog.surface_edges', return_value=[{'candidate_id': '0'}]) as read:
                result = input_catalog.inspect(app, [str(path)], selection)
                self.assertEqual(result['surface_edges']['sha256'], selection['sha256'])
                read.assert_called_once_with(doc, tree)
                path.write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, '版本已变化'):
                    input_catalog.inspect(app, [str(path)], selection)
                self.assertEqual(read.call_count, 1)
            doc.Close.assert_not_called()

    def test_surface_failure_closes_only_document_opened_by_catalog(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'a.CATPart'; path.write_bytes(b'a')
            tree = [{'collection': 'HybridShapes', 'name': 'A'}]
            doc = SimpleNamespace(Saved=True, Part=object(), Close=Mock())
            docs = collection(); docs.Open = Mock(return_value=doc)
            surface = {'source': 'source_0', 'sha256': input_catalog.digest(path), 'object_path': tree}
            with patch('ai_cad.input_catalog.objects', return_value=([{'label': 'A', 'object_path': tree}], [])), \
                 patch('ai_cad.input_catalog.surface_edges', side_effect=ValueError('not surface')):
                with self.assertRaisesRegex(ValueError, 'not surface'):
                    input_catalog.inspect(SimpleNamespace(Documents=docs), [str(path)], surface)
            doc.Close.assert_called_once()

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
            request['surface'] = {'source': 'source_0', 'sha256': input_catalog.digest(path),
                                  'object_path': [{'collection': 'HybridShapes', 'name': 'A'}]}
            with patch('ai_cad.input_catalog.inspect', return_value={}) as inspect:
                app.input_catalog(request)
                self.assertEqual(inspect.call_args.args[2], request['surface'])
            request['surface']['source'] = 'source_99'
            with self.assertRaisesRegex(ValueError, 'surface catalog selection'):
                app.input_catalog(request)


if __name__ == '__main__':
    unittest.main()
