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

    def test_preview_reuses_registered_orientation_on_translated_points(self):
        spec = dict(point_pairs=[['a','b'],['c','d']], column_binding='axis',positive_normal=[0,1,0])
        points = dict(a=[10,30,60],b=[10,50,60],c=[10,30,20],d=[10,50,20],
                      axis=[0,40,40, 10,40,40, 20,40,40])
        from ai_cad.steering_wheel import design_inputs
        def check(coords):
            geometry = {k:dict(family='point',positions_mm=v) for k,v in coords.items()}
            geometry['axis'].update(family='curve',direction=[-1,0,0])
            design_inputs.check_symmetry_inputs(spec,geometry)
        check(points)
        rotated = {k:[v[0],-v[2],v[1]] for k,v in points.items()}
        with self.assertRaisesRegex(ValueError,'设计坐标方向'):
            check(rotated)

    def test_full_preview_checks_seven_selected_objects_before_showing_edges(self):
        from clients.plugin_panel import role_choices
        from ai_cad.steering_wheel import design_inputs
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            workflow = Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json'
            definition = json.loads(workflow.read_text(encoding='utf8'))
            roles = definition['input_roles']
            paths = [root/'外观.CATPart', root/'开关.CATPart']
            docs, sources, bindings = [], {}, {}
            for i, path in enumerate(paths):
                path.write_bytes(path.name.encode())
                key = f'source_{i}'
                sources[key] = {'path': str(path), 'sha256': input_catalog.digest(path),
                                'unit': 'mm', 'coordinate_system': 'design_global'}
                features = []
                for role, spec in roles.items():
                    if (role in ('开关包络','左侧特征点4','管柱轴线')) != bool(i):
                        continue
                    name = '客户管柱' if role == '管柱轴线' else role
                    features.append(SimpleNamespace(Name=name, family=spec['family']))
                    bindings[role] = {'source': key, 'object_path': [
                        {'collection': 'HybridBodies', 'name': '设计'},
                        {'collection': 'HybridShapes', 'name': name}]}
                group = SimpleNamespace(Name='设计', HybridShapes=collection(*features))
                docs.append(SimpleNamespace(FullName=str(path), Saved=True, Close=Mock(),
                                            Part=SimpleNamespace(HybridBodies=collection(group))))
            host = SimpleNamespace(Documents=collection(*docs))
            app = Application(root/'service', {'full': definition}, connector_factory=lambda b: lambda: host,
                              worker_context=lambda enabled: None)
            self.addCleanup(app.close)
            req = {'workflow': 'full', 'files': list(map(str, paths)), 'binding': {'pid': 1}}
            catalog = app.input_catalog(req)
            self.assertEqual(len(catalog['objects']), 7)
            self.assertFalse(catalog['coordinates_verified'])
            from clients.plugin_panel import match_roles
            found,missing = match_roles(catalog)
            self.assertEqual(missing,['管柱轴线'])
            self.assertEqual(found['开关包络'],bindings['开关包络'])
            registered = app.workflows['full']['external_objects']
            old = {k:a['sha256'] for k,a in registered.items()}
            try:
                for asset,source in zip(registered.values(), sources.values(),strict=True):
                    asset['sha256']=source['sha256']
                verified=app.input_catalog(req)
                self.assertTrue(verified['coordinates_verified'])
                self.assertEqual(match_roles(verified),(found,missing))
            finally:
                for k,asset in registered.items():asset['sha256']=old[k]
            choices = role_choices(catalog['objects'], 'A面')
            self.assertEqual(choices[0][1]['object_path'], bindings['A面']['object_path'])
            self.assertEqual(len(role_choices(catalog['objects'], '管柱轴线')), 7)
            req.update(surface={**bindings['A面'], 'sha256': sources['source_0']['sha256']},
                       design_inputs={'sources': sources, 'bindings': bindings})
            coords = {'左侧特征点1':[0,-5,10], '左侧特征点3':[0,5,10],
                      '左侧特征点2':[0,-6,-10], '左侧特征点4':[0,6,-10],
                      '客户管柱':[-10,0,0, 0,0,0, 10,0,0]}
            def read_geometry(doc, obj):
                return {'family':obj.family, 'positions_mm':coords.get(obj.Name)}
            with patch.object(design_inputs,'_column_direction',return_value=[1,0,0]) as axis, \
                 patch.object(design_inputs, '_measure', side_effect=read_geometry) as measure, \
                 patch.object(input_catalog, 'surface_edges', return_value=[{'candidate_id': '1'}]) as edges:
                self.assertEqual(app.input_catalog(req)['surface_edges']['candidates'][0]['candidate_id'], '1')
                self.assertEqual(measure.call_count, 7)
                from tests.test_auto_selection import geometry
                from ai_cad.input_bindings import compile_design_request, verify
                catalog_edges, curves = geometry()
                def intersection(app, workflow):
                    return dict(input_snapshot=workflow['input_snapshot'], candidates=curves)
                with patch.object(input_catalog, 'surface_edges', return_value=catalog_edges), \
                     patch.object(input_catalog, 'section_curves', side_effect=intersection):
                    resolved = app.input_catalog(dict(req, automatic=True))['resolved_inputs']
                    compiled, _ = compile_design_request(definition, resolved)
                    frozen = compiled['input_snapshot']
                    verify(frozen)
                    self.assertEqual(frozen['selection_review']['sections']['method'], 'automatic')
                    curves.pop()
                    with self.assertRaisesRegex(ValueError, '截交'):
                        app.input_catalog(dict(req, automatic=True))
                    self.assertIsNone(app.active)
                axis.return_value = [0,1,0]
                with self.assertRaisesRegex(ValueError,'管柱轴线与对称基准'):
                    app.input_catalog(req)
                axis.return_value = [1,0,0]
                coords['左侧特征点4'][1] += 1
                with self.assertRaisesRegex(ValueError,'特征点的配对'):
                    app.input_catalog(req)
                coords['左侧特征点4'][1] -= 1
                edges.assert_called_once()
                features = docs[1].Part.HybridBodies.Item(1).HybridShapes
                envelope = next(features.Item(i) for i in range(1,features.Count+1)
                                if features.Item(i).Name=='开关包络')
                envelope.family = 'point'
                with self.assertRaisesRegex(ValueError, '开关包络.*曲面.*点'):
                    app.input_catalog(req)
                self.assertIsNone(app.active)
                edges.assert_called_once()
                first = bindings['左侧特征点1']
                bindings['左侧特征点1'] = bindings['左侧特征点2']
                with self.assertRaisesRegex(ValueError, '同一个对象'):
                    app.input_catalog(req)
                bindings['左侧特征点1'] = first
                req['surface'] = {**bindings['管柱轴线'], 'sha256': sources['source_0']['sha256']}
                with self.assertRaisesRegex(ValueError, 'A 面不一致'):
                    app.input_catalog(req)
                paths[1].write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'version changed'):
                    app.input_catalog(req)
            for doc in docs:
                doc.Close.assert_not_called()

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
