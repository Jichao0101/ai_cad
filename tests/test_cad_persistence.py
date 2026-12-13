"""保存无效不得让内存测量成为已完成工序的证据。"""
import tempfile
import unittest
import hashlib
from pathlib import Path
from unittest.mock import Mock, patch

from ai_cad.steering_wheel import cad_execution, cad_documents, runtime
from ai_cad.steering_wheel import reference_baffle


class CadPersistenceTests(unittest.TestCase):
    def test_changed_dependency_blocks_dispatch_until_original_restored(self):
        definition = runtime.read(Path(__file__).parent/'fixtures/steering_baffle_flow.json')
        gate = runtime.stage_gate
        def execute(folder, step, parameters, inputs, path):
            path.write_bytes(b'original')
            return path, {'volume_mm3': 23000}
        def alter(folder, state, step):
            result = gate(folder, state, step)
            if step['id']=='datum':
                (folder/state['outputs']['basis']['file']).write_bytes(b'replaced')
            return result
        with tempfile.TemporaryDirectory() as directory, patch.object(
                cad_execution, 'execute', side_effect=execute) as dispatch:
            with patch.object(runtime,'stage_gate',side_effect=alter), patch.object(runtime.traceback,'print_exc'):
                folder,state=runtime.start(definition,{},directory)
            self.assertEqual(state['status'],'execution_error')
            self.assertEqual(state['failed_step'],'baffle')
            self.assertIn('basis',state['error'])
            self.assertEqual(state['completed'],['datum'])
            self.assertEqual([e['phase'] for e in state['executions']],['output_registered'])
            self.assertIsNone(runtime.execution_recovery_report(folder,state)['available_command'])
            with self.assertRaisesRegex(ValueError,'asset changed'):
                runtime.retry(folder,state['revision'])
            self.assertEqual(dispatch.call_count,1)
            (folder/state['outputs']['basis']['file']).write_bytes(b'original')
            self.assertEqual(runtime.execution_recovery_report(folder,state)['available_command'],'retry')
            resumed=runtime.retry(folder,state['revision'])
            self.assertEqual(resumed['status'],'completed')
            self.assertEqual([c.args[1]['id'] for c in dispatch.call_args_list],['datum','baffle'])

    def test_copy_drift_blocks_open(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            source = folder/'source.CATPart'
            source.write_bytes(b'original')
            inputs = {'source':{'file':source.name,'sha256':runtime.digest(source)}}
            with patch.object(cad_execution.cad_session,'connect') as connect, patch.object(
                    cad_execution.shutil,'copyfile',side_effect=lambda _,dst:dst.write_bytes(b'changed')):
                with self.assertRaisesRegex(ValueError,'工作副本'):
                    cad_execution.execute(folder,{'operation':'edge_fillet'}, {}, inputs, folder/'stage')
                connect.return_value.Documents.Open.assert_not_called()

    def test_save_intent_precedes_host_call_and_disk_receipt_matches_output(self):
        definition=runtime.read(Path(__file__).parent/'fixtures/steering_baffle_flow.json')
        definition['steps']=definition['steps'][:1]
        with tempfile.TemporaryDirectory() as directory:
            def execute(folder,step,parameters,inputs,path):
                path=path.with_suffix('.CATPart');doc=Mock()
                def save(filename):
                    saved=runtime.read(folder/'state.json')
                    self.assertEqual(saved['executions'][-1]['saves'][-1]['phase'],'started')
                    self.assertEqual(saved['completed'],[])
                    Path(filename).write_bytes(b'CAD output')
                doc.SaveAs.side_effect=save
                cad_documents.save_document(doc,path,save_as=True)
                return path,{}
            with patch.object(cad_execution,'execute',side_effect=execute):
                folder,state=runtime.start(definition,{},directory)
            record=runtime.read(folder/'state.json')['executions'][-1]
            self.assertEqual([r['phase'] for r in record['saves']],['started','returned','verified'])
            self.assertEqual(record['sha256'],record['saves'][-1]['sha256'])
            self.assertEqual(state['status'],'completed')

    def test_partial_save_exception_and_post_save_failure_both_require_reconciliation(self):
        definition=runtime.read(Path(__file__).parent/'fixtures/steering_baffle_flow.json')
        definition['steps']=definition['steps'][:1]
        for failure in ('during_save','after_save','after_export'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as directory:
                def execute(folder,step,parameters,inputs,path):
                    path=path.with_suffix('.CATPart');doc=Mock()
                    def save(filename):
                        Path(filename).write_bytes(b'CAD output')
                        if failure=='during_save':raise OSError('save interrupted')
                    doc.SaveAs.side_effect=save
                    doc.ExportData.side_effect=lambda filename,format:save(filename)
                    with cad_documents.owned_document(doc):
                        if failure=='after_export':
                            cad_documents.save_document(doc,path.with_suffix('.stp'),export_format='stp')
                        else:cad_documents.save_document(doc,path,save_as=True)
                        raise RuntimeError('reply failed after save')
                with patch.object(cad_execution,'execute',side_effect=execute):
                    folder,state=runtime.start(definition,{},directory)
                record=state['executions'][-1]
                self.assertEqual(record['saves'][-1]['phase'],'started' if failure=='during_save' else 'verified')
                self.assertEqual(record['saves'][-1]['method'],'ExportData' if failure=='after_export' else 'SaveAs')
                self.assertEqual(record['cleanup'][0]['status'],'closed')
                self.assertEqual(state['completed'],[])
                self.assertEqual(state['outputs'],{})
                self.assertTrue((folder/record['saves'][-1]['file']).is_file())
                before=(folder/'state.json').read_bytes()
                with patch.object(cad_execution,'execute') as again:
                    with self.assertRaisesRegex(ValueError,'reconciliation'):
                        runtime.retry(folder,state['revision'])
                    again.assert_not_called()
                self.assertEqual((folder/'state.json').read_bytes(),before)

    def test_save_as_requires_nonempty_file_and_observer_does_not_leak(self):
        with tempfile.TemporaryDirectory() as directory:
            for empty in (False,True):
                path=Path(directory)/str(empty);doc=Mock();records=[]
                if empty:doc.SaveAs.side_effect=lambda filename:Path(filename).write_bytes(b'')
                with cad_documents.observe_effects(records.append):
                    with self.assertRaises((OSError,RuntimeError)) as caught:
                        cad_documents.save_document(doc,path,save_as=True)
                self.assertEqual(caught.exception.cad_save['phase'],'returned')
                self.assertEqual([r['phase'] for r in records],['started','returned'])
                doc.SaveAs.side_effect=lambda filename:Path(filename).write_bytes(b'valid')
                cad_documents.save_document(doc,path,save_as=True)
                self.assertEqual(len(records),2)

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
        axis = Mock(OriginType=0, ZAxisType=0)
        axis.GetOrigin.return_value = [0, 0, 0]
        axis.GetZAxis.return_value = [1, 0, 0]
        def values(obj, method, count):
            return getattr(obj, method)() if obj is axis else obj.plane
        def measure(thickness=8.4):
            return reference_baffle.measure_planes(doc, Mock(), {
                'thickness_mm':thickness, 'bottom_reserved_thickness_mm':3,
                'upstream_bindings':{'axis_path':[{'collection':'AxisSystems','name':'B10_AssociativeAxis'}]}})
        with patch.object(reference_baffle,'_values',side_effect=values), patch.object(
                reference_baffle,'resolve_object',return_value=axis):
            measured=measure()
            self.assertEqual(measured['q03_planar_observation']['status'],'not_executed')
            result=measured['q06_measurement']
            self.assertAlmostEqual(result['cap_separation_mm'],8.4)
            self.assertAlmostEqual(result['neutral_to_base_mm'],7.2)
            self.assertTrue(result['technical_consistency'])
            self.assertAlmostEqual(result['bottom_reserve_mm'],3)
            geometric.update(side=Mock(GeometryName=7,plane=[0,0,0,0,0,1,3,-4,0]),
                             parallel=Mock(GeometryName=7,plane=[0,0,0,1,0,0,0,1,0]),
                             curved=Mock(GeometryName=4))
            selected.extend(['side','curved','parallel'])
            doc.Selection.Count2=len(selected)
            measured=measure(9)
            obs=measured['q03_planar_observation']
            self.assertEqual((obs['face_count'],obs['cap_count'],obs['nonplanar_count']),(5,2,1))
            self.assertEqual(obs['min_absolute_deg'],0)
            self.assertAlmostEqual(obs['max_absolute_deg'],53.130102354)
            self.assertEqual([r['face_index'] for r in obs['planar_sides']],[3,5])
            result=measured['q06_measurement']
            self.assertAlmostEqual(result['cap_separation_mm'],8.4)
            self.assertFalse(result['technical_consistency'])
            selected.append('extra');doc.Selection.Count2=len(selected)
            with self.assertRaisesRegex(ValueError,'exactly two'):
                measure()
            doc.Selection.Count2=2
            from ai_cad.steering_wheel import checks
            from ai_cad.engineering_report import summary_lines
            step = dict(id='solid', operation='reference_baffle_solid', output='baffle',
                        engineering_rules=['Q06.baffle_thickness'])
            axis.GetZAxis.return_value = [-1,0,0]
            wrong = measure()
            self.assertAlmostEqual(wrong['q06_measurement']['neutral_to_base_mm'],-7.2)
            with self.assertRaisesRegex(ValueError,'底部预留'):
                checks.evaluate(step,wrong)
            wrong['q06_measurement']['source']='reopened_catpart'
            state = dict(flow=dict(engineering_checks=['Q06'],steps=[step]),run_id='test',revision=1,
                         outputs=dict(baffle=dict(file='test.CATPart',sha256='digest',measurements=wrong)))
            report = checks.engineering_report(state)
            self.assertEqual(report['rule_counts']['not_executed'],1)
            self.assertIn('重开零件后，沿管柱轴系 +Z，基面相对原点 0 mm，底部预留 -11.4 mm',
                          ''.join(summary_lines(report)).replace('-0 mm','0 mm'))
            axis.GetZAxis.return_value = [1,0,0]
            axis.GetOrigin.return_value = [1,0,0]
            self.assertFalse(measure()['q06_measurement']['technical_consistency'])
            geometric.update({'辐板关联XY基面':plane(1),'辐板中性面':plane(8.5),
                              'lower':plane(4),'upper':plane(13)})
            for name in ('lower','辐板中性面','辐板关联XY基面'):
                geometric[name].plane[4] = -1
            changed = measure(9)
            self.assertTrue(changed['q06_measurement']['technical_consistency'])
            self.assertFalse(checks.evaluate(step,changed)[0]['passed'])
            axis.GetZAxis.return_value = [0,0,1]
            with self.assertRaisesRegex(ValueError,'perpendicular'):
                measure()
            axis.OriginType=1
            with self.assertRaisesRegex(ValueError,'updated geometric origin'):
                measure()
        doc.Selection.Clear.assert_called()

    def test_baffle_requires_persisted_body_before_measurement(self):
        from contextlib import nullcontext
        first, reopened, body = Mock(), Mock(), Mock()
        node = first.Part
        for collection,name in [('HybridBodies','工作界面'),('HybridBodies','2.辐板结构创建'),
                                ('HybridSketches','辐板草绘面')]:
            group = getattr(node,collection)
            group.Count = 1
            node = group.Item.return_value
            node.Name = name
        profile = dict(profile_geometry_valid=1, up_to_date=1, unsatisfied_constraints=0,
                       closed_max_error_mm=0, profile_alignment_error_mm=0, profile_dimension_error_mm=0,
                       vertices_mm=[[0,45],[-35,45],[-65,21],[-65,-43],[-39,-66],[0,-66]])
        reopened.Part.Bodies.Count = 1
        reopened.Part.Bodies.Item.return_value = body
        body.Name = '辐板'
        body.Shapes.Item.return_value.DraftDomains.Item.return_value.DraftAngle.Value = 10
        events = []
        def acquire(app, method, path):
            events.append(method)
            if len(events)==3 and fail:
                raise RuntimeError('cannot reopen')
            return nullcontext(first if len(events)==1 else reopened)
        params = dict(draft_angle_deg=10,draft_second_angle_deg=10)
        with tempfile.TemporaryDirectory() as directory, patch.object(
                cad_execution.cad_session,'connect'), patch.object(cad_execution,'acquire_document',acquire), patch.object(
                cad_execution,'save_document',side_effect=lambda *a,**kw:events.append('save')), patch.object(
                reference_baffle,'measure_profile',return_value=profile), patch.object(
                reference_baffle,'create_solid'), patch.object(cad_execution,'_body_metrics',return_value={}), patch.object(
                reference_baffle,'measure_planes',return_value={'q06_measurement':{}}) as measure:
            folder = Path(directory)
            (folder/'source.CATPart').write_bytes(b'profile')
            for fail in (True, False):
                events.clear()
                args = (folder,dict(operation='reference_baffle_solid'),params,
                        {'source':{'file':'source.CATPart', 'measurements':profile,
                                   'sha256': hashlib.sha256((folder/'source.CATPart').read_bytes()).hexdigest()}},folder/f'solid-{fail}')
                if fail:
                    with self.assertRaisesRegex(RuntimeError,'cannot reopen'):
                        cad_execution.execute(*args)
                    measure.assert_not_called()
                else:
                    _, result = cad_execution.execute(*args)
                    measure.assert_called_once_with(reopened,body,params)
                    self.assertEqual(result['profile_input_readback']['max_vertex_delta_mm'],0)
                    self.assertEqual(result['q06_measurement']['source'],'reopened_catpart')
                self.assertEqual(events,['Open','save','Open'])

    def run_step(self, save_effect, volume=42):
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
            reopened = Mock(FullName=str(output))
            app.Documents.Open.side_effect = [doc,reopened]
            metrics = {'volume_mm3':42, 'area_mm2':12}
            observation = {'status':'not_executed','reason':'no surface'}
            with patch.object(cad_execution.cad_session, 'connect', return_value=app), patch.object(
                cad_execution.reference_rim, 'create', return_value=metrics
            ) as create, patch.object(cad_execution.reference_rim,'measure',return_value=dict(metrics,volume_mm3=volume)
            ) as measure, patch.object(cad_execution.clearance,'rim_clearance',return_value=observation) as clearance:
                try:
                    result = cad_execution.execute(folder, {'operation': 'reference_rim'}, {},
                                                   {'source': {'file': source.name, 'sha256': hashlib.sha256((source).read_bytes()).hexdigest()}}, output)
                    self.assertEqual(result, (output,dict(metrics,reopened_verified=True,rim_clearance=observation)))
                    measure.assert_called_once_with(reopened)
                    clearance.assert_called_once_with(reopened,'reference_rim',42)
                finally:
                    doc.Save.assert_called_once()
                    doc.SaveAs.assert_not_called()
                    doc.Close.assert_called_once()
                    if measure.called:
                        reopened.Close.assert_called_once()
                    else:
                        clearance.assert_not_called()
                    create.assert_called_once_with(doc,{'source':{'file':source.name,
                        'sha256':hashlib.sha256(source.read_bytes()).hexdigest()}})
                    self.assertEqual(source.read_bytes(), b'upstream')

    def test_save_returning_without_writing_is_a_technical_error(self):
        with self.assertRaisesRegex(RuntimeError, 'did not persist new features'):
            self.run_step(lambda output: None)

    def test_rim_reopen_volume_drift_stops_the_stage(self):
        with self.assertRaisesRegex(ValueError,'实体测量不一致'):
            self.run_step(lambda output: output.write_bytes(b'new geometry'),volume=43)

    def test_changed_file_requires_reopen_and_clearance_observation(self):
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
                                          {'source':{'file':source.name, 'sha256': hashlib.sha256((source).read_bytes()).hexdigest()}},output)
            doc.Save.assert_called_once();doc.Close.assert_called_once();doc.SaveAs.assert_not_called()
