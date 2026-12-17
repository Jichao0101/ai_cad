"""执行端文档归属及双重失败契约；COM替身不代表宿主验收。"""
import tempfile
import unittest
import hashlib
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

from ai_cad.steering_wheel import cad_execution, runtime, cad_documents
from ai_cad.steering_wheel import clearance, combine, coverage, solid_domains
from ai_cad.steering_wheel import column_axis, symmetry_points, surface_projection, circular_profile, plane_surface


class DocumentCleanupTests(unittest.TestCase):
    def test_wheel_trials_open_independent_copies_and_preserve_interruption(self):
        from ai_cad.steering_wheel import wheel_search as ws
        from ai_cad.engineering_report import review_lines
        for fail in (False, True):
            with self.subTest(interrupted=fail),tempfile.TemporaryDirectory() as tmp,ExitStack() as stack:
                root=Path(tmp)
                source=root/'locators.CATPart'
                source.write_bytes(b'baseline')
                host=Mock()
                paths=[]
                def open_copy(filename):
                    path=Path(filename)
                    self.assertNotEqual(path,source)
                    self.assertEqual(path.read_bytes(),b'baseline')
                    paths.append(path)
                    if fail and len(paths)==3:
                        raise AttributeError('<unknown>.Open')
                    doc=Mock(FullName=filename)
                    doc.Close.side_effect=lambda: self.assertTrue(path.exists())
                    return doc
                host.Documents.Open.side_effect=open_copy
                if fail:
                    host.Documents.NewFrom.return_value.Close.side_effect=RuntimeError('host unavailable')
                limits={'A面':.1,'开关包络':.1}
                for obj,method in [(ws.middle_search,'set_position'),(ws.bridges,'verify_middle_supports'),
                                   (ws.reference_spoke,'assemble_spokes')]:
                    stack.enter_context(patch.object(obj,method))
                stack.enter_context(patch.object(ws,'measure',side_effect=[dict(limits,volume_mm3=v) for v in (3,7,5)]))
                params=dict(wheel_limits_mm=limits,middle_limits_mm=limits,middle_supports=[],
                            middle={'boundary':{'surface_path':[]}},switch_binding='envelope',wheel_groups=[])
                inputs={'switch':dict(file='switch.CATPart',input_manifest={'objects':{'envelope':[]}})}
                search=dict(status='eligible',initial=limits,trials=[limits,limits])
                progress={}
                def observe(r):
                    if r['kind']=='wheel_trial': progress[r['index']]=r
                stack.enter_context(cad_documents.observe_effects(observe))
                args=host,source,root,inputs,params,search
                if fail:
                    with self.assertRaises(AttributeError) as caught:
                        ws.evaluate(*args)
                    self.assertEqual(caught.exception.cad_document['phase'],'acquisition_unknown')
                    self.assertEqual(caught.exception.cad_cleanup[-1]['status'],'close_failed')
                    self.assertEqual(progress[3]['phase'],'opening')
                    self.assertTrue(paths[-1].exists())
                    review=dict(version='test',steps=[],instructions=[],issues=[],changes=[],
                                failed_trial=progress,status='execution_error')
                    self.assertIn('3/3 · 打开副本',''.join(review_lines(review)))
                else:
                    result=ws.evaluate(*args)
                    self.assertEqual(result['selected']['wheel']['volume_mm3'],7)
                    self.assertTrue(all(not path.exists() for path in paths))
                self.assertEqual(progress[2]['wheel']['volume_mm3'],7)
                self.assertEqual(len(set(paths)),3)
                self.assertEqual(source.read_bytes(),b'baseline')
                host.Documents.NewFrom.assert_called_once_with(str(root/'switch.CATPart'))

    def test_stage_scope_rejects_external_inputs_and_existing_outputs_before_cad(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);folder=root/'run';folder.mkdir()
            existing=folder/'existing.CATPart';existing.write_bytes(b'keep')
            cases=[(root/'outside',{}),
                   (folder/'fresh',{'source':{'file':'../outside.CATPart'}}),
                   (folder/'existing',{})]
            for path,inputs in cases:
                with self.subTest(path=path,inputs=inputs):
                    with patch.object(cad_execution.cad_session,'connect') as connect:
                        with self.assertRaises(ValueError):
                            cad_execution.execute(folder,{'operation':'edge_fillet'},{},inputs,path)
                        connect.assert_not_called()
            self.assertEqual(existing.read_bytes(),b'keep')

    def test_acquisition_intent_is_persisted_before_host_call_and_unknown_result_blocks_retry(self):
        definition=runtime.read(Path(__file__).parent/'fixtures/steering_baffle_flow.json')
        definition['steps']=definition['steps'][:1]
        with tempfile.TemporaryDirectory() as directory:
            app=Mock()
            def execute(folder,step,parameters,inputs,path):
                def acquire(_):
                    record=runtime.read(folder/'state.json')['executions'][-1]['documents'][-1]
                    self.assertEqual(record['phase'],'acquiring')
                    raise RuntimeError('host reply lost')
                app.Documents.NewFrom.side_effect=acquire
                with cad_documents.acquire_document(app,'NewFrom','input.CATPart'):
                    self.fail('No document was returned')
            with patch.object(cad_execution,'execute',side_effect=execute):
                folder,state=runtime.start(definition,{},directory)
            self.assertEqual(state['executions'][-1]['document_failure']['phase'],'acquisition_unknown')
            before=(folder/'state.json').read_bytes()
            with self.assertRaisesRegex(ValueError,'reconciliation'):
                runtime.retry(folder,state['revision'])
            self.assertEqual((folder/'state.json').read_bytes(),before)

    def test_document_observer_records_closed_after_normal_and_failed_body(self):
        for fail in (False,True):
            with self.subTest(fail=fail):
                records=[];app=Mock()
                with cad_documents.observe_effects(records.append):
                    try:
                        with cad_documents.acquire_document(app,'Add'):
                            if fail:raise ValueError('body failed')
                    except ValueError:
                        self.assertTrue(fail)
                self.assertEqual([r['phase'] for r in records],['acquiring','acquired','closed'])
                self.assertEqual(len({r['id'] for r in records}),1)
                app.Documents.Add.return_value.Close.assert_called_once()

    def test_failed_acquired_event_still_releases_owned_document(self):
        app=Mock();records=[]
        def observe(record):
            records.append(record)
            if record['phase']=='acquired':raise OSError('evidence unavailable')
        with cad_documents.observe_effects(observe):
            with self.assertRaisesRegex(OSError,'evidence unavailable'):
                with cad_documents.acquire_document(app,'Add'):
                    self.fail('Failed evidence must stop before modifications')
        app.Documents.Add.return_value.Close.assert_called_once()
        self.assertEqual(records[-1]['phase'],'closed')

    def test_geometry_readers_use_owned_temporary_documents_on_reference_failure(self):
        cases = [
            (column_axis, lambda app: column_axis.extract(app,'input.CATPart',[],[0,0,1])),
            (symmetry_points, lambda app: symmetry_points.extract(app,'input.CATPart',[[[],[]],[[],[]]],[1,0,0])),
            (surface_projection, lambda app: surface_projection.project(app,'input.CATPart',[],[0,0,0],[0,0,1],10)),
            (circular_profile, lambda app: circular_profile.extract(app,'input.CATPart',[],{'origin_mm':[0,0,0],'z':[0,0,1]},1)),
            (plane_surface, lambda app: plane_surface.extract(app,'input.CATPart',[],[0,0,1])),
            (plane_surface, lambda app: plane_surface.point_distance(app,'input.CATPart',[],[0,0,0])),
        ]
        for module, invoke in cases:
            with self.subTest(module=module.__name__, invoke=invoke):
                app=Mock(); doc=app.Documents.NewFrom.return_value
                doc.Close.side_effect=RuntimeError('close failed')
                with patch.object(module,'resolve_object',side_effect=ValueError('reference failed')):
                    with self.assertRaisesRegex(ValueError,'reference failed') as caught:
                        invoke(app)
                app.Documents.Open.assert_not_called()
                app.Documents.NewFrom.assert_called_once_with('input.CATPart')
                doc.Close.assert_called_once()
                self.assertEqual(caught.exception.cad_cleanup[0]['status'],'close_failed')

    def test_clearance_second_open_failure_releases_first_and_preserves_open_error(self):
        app=Mock(); first=Mock()
        first.Close.side_effect=RuntimeError('close failed')
        app.Documents.NewFrom.side_effect=[first,ValueError('second open failed')]
        with self.assertRaisesRegex(ValueError,'second open failed') as caught:
            clearance.measure(app,'first.CATPart','second.CATPart')
        first.Close.assert_called_once()
        self.assertEqual(caught.exception.cad_cleanup[0]['status'],'close_failed')

    def test_combination_reads_snapshot_and_preserves_copy_failure(self):
        app=Mock(); doc=app.Documents.NewFrom.return_value
        doc.Selection.Clear.side_effect=ValueError('selection failed')
        doc.Close.side_effect=RuntimeError('close failed')
        with self.assertRaisesRegex(ValueError,'selection failed'):
            combine.create(app,Mock(),[('first','first.CATPart'),('second','second.CATPart')])
        app.Documents.Open.assert_not_called()
        doc.Close.assert_called_once()

    def test_coverage_releases_source_and_target_after_measurement_failure(self):
        app=Mock(); working=app.Documents.Add.return_value; source=app.Documents.NewFrom.return_value
        source.GetWorkbench.side_effect=ValueError('measurement failed')
        source.Close.side_effect=RuntimeError('source close failed')
        working.Close.side_effect=RuntimeError('target close failed')
        with self.assertRaisesRegex(ValueError,'measurement failed') as caught:
            coverage.measure(app,'first.CATPart','second.CATPart')
        app.Documents.Open.assert_not_called()
        source.Close.assert_called_once(); working.Close.assert_called_once()
        self.assertEqual(len(caught.exception.cad_cleanup),2)

    def test_solid_domains_releases_source_if_target_creation_fails(self):
        app=Mock(); source=app.Documents.NewFrom.return_value
        source.GetWorkbench.return_value.GetMeasurable.return_value.Volume=1.0
        source.Close.side_effect=RuntimeError('close failed')
        app.Documents.Add.side_effect=ValueError('target creation failed')
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError,'target creation failed'):
                solid_domains.measure(app,'input.CATPart',Path(directory)/'output.stp')
        app.Documents.Open.assert_not_called()
        source.Close.assert_called_once()

    def test_owned_document_closes_after_success(self):
        doc = Mock()
        with cad_documents.owned_document(doc) as owned:
            self.assertIs(owned, doc)
            doc.Close.assert_not_called()
        doc.Close.assert_called_once()

    def test_primary_failure_survives_close_failure(self):
        doc = Mock()
        doc.Close.side_effect = RuntimeError('close unavailable')
        primary = ValueError('invalid geometry')
        with self.assertRaises(ValueError) as caught:
            with cad_documents.owned_document(doc):
                raise primary
        self.assertIs(caught.exception, primary)
        self.assertEqual(primary.cad_cleanup[0]['status'], 'close_failed')
        self.assertEqual(primary.cad_cleanup[0]['error'], 'close unavailable')

    def test_cleanup_success_is_attached_to_primary_failure(self):
        doc = Mock()
        with self.assertRaisesRegex(ValueError, 'construction') as caught:
            with cad_documents.owned_document(doc):
                raise ValueError('construction')
        self.assertEqual(caught.exception.cad_cleanup[0]['status'], 'closed')

    def test_close_failure_after_success_is_not_swallowed(self):
        doc = Mock()
        doc.Close.side_effect = RuntimeError('close unavailable')
        with self.assertRaisesRegex(RuntimeError, 'close unavailable') as caught:
            with cad_documents.owned_document(doc):
                pass
        self.assertEqual(caught.exception.cad_cleanup[0]['status'], 'close_failed')

    def test_wrong_document_is_neither_used_nor_closed(self):
        doc = Mock(FullName=str(Path('user.CATPart').resolve()))
        with self.assertRaisesRegex(ValueError, 'different open document') as caught:
            with cad_documents.owned_document(doc, Path('generated.CATPart')):
                self.fail('Ownership rejection must precede mutation')
        doc.Close.assert_not_called()
        self.assertEqual(caught.exception.cad_cleanup[0]['status'], 'ownership_unverified')

    def test_interrupted_close_is_not_recorded_as_closed(self):
        doc = Mock()
        doc.Close.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt) as caught:
            with cad_documents.owned_document(doc):
                pass
        self.assertEqual(caught.exception.cad_cleanup[0]['status'], 'close_failed')

    def test_all_owned_documents_are_attempted_and_original_error_preserved(self):
        docs = [Mock(), Mock(), Mock()]
        docs[0].Close.side_effect = RuntimeError('first close failed')
        docs[2].Close.side_effect = RuntimeError('last close failed')
        primary = ValueError('import failed')
        with self.assertRaises(ValueError) as caught:
            with ExitStack() as stack:
                for doc in docs:
                    stack.enter_context(cad_documents.owned_document(doc))
                raise primary
        self.assertIs(caught.exception, primary)
        for doc in docs:
            doc.Close.assert_called_once()
        self.assertEqual([r['status'] for r in primary.cad_cleanup],
                         ['close_failed', 'closed', 'close_failed'])

    def test_runtime_persists_primary_and_cleanup_errors(self):
        definition = runtime.read(Path(__file__).parent/'fixtures/steering_baffle_flow.json')
        definition['steps'] = definition['steps'][:1]
        doc = Mock()
        doc.Close.side_effect = RuntimeError('close failed')
        def fail(*args):
            with cad_documents.owned_document(doc):
                raise ValueError('construction failed')
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(cad_execution, 'execute', side_effect=fail):
                folder, state = runtime.start(definition, {}, directory)
            saved = runtime.read(folder/'state.json')
        self.assertEqual(saved['status'], 'execution_error')
        self.assertEqual(saved['error'], 'construction failed')
        self.assertEqual(saved['completed'], [])
        self.assertEqual(saved['executions'][-1]['cleanup'][0]['error'], 'close failed')

    def test_execution_branch_preserves_build_error_and_closes_only_matching_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder/'source.CATPart'
            source.write_bytes(b'original')
            for matching in (True, False):
                with self.subTest(matching=matching):
                    target = folder/('target-'+str(matching)+'.CATPart')
                    doc = Mock(FullName=str(target if matching else source))
                    doc.Close.side_effect = RuntimeError('close failed')
                    app = Mock()
                    app.Documents.Open.return_value = doc
                    with patch.object(cad_execution.cad_session,'connect',return_value=app), \
                         patch.object(cad_execution.edge_fillet,'create',side_effect=ValueError('build failed')) as build:
                        with self.assertRaises(ValueError) as caught:
                            cad_execution.execute(folder,{'operation':'edge_fillet'}, {},
                                                  {'source':{'file':source.name, 'sha256': hashlib.sha256((source).read_bytes()).hexdigest()}}, target)
                    if matching:
                        self.assertEqual(str(caught.exception),'build failed')
                        build.assert_called_once()
                        doc.Close.assert_called_once()
                    else:
                        build.assert_not_called()
                        doc.Close.assert_not_called()
                    doc.Save.assert_not_called()
                    self.assertEqual(source.read_bytes(),b'original')


if __name__ == '__main__':
    unittest.main()
