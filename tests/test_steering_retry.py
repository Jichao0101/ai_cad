import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch, Mock
from ai_cad.steering_wheel import runtime


class RetryTests(unittest.TestCase):
    def test_metadata_sharing_conflict_retries_only_replace(self):
        from ai_cad import publication
        denied = PermissionError('sharing conflict')
        denied.winerror = 5
        with patch.object(publication.time, 'sleep'), patch.object(publication.os, 'replace') as replace:
            replace.side_effect = [denied, None]
            publication.replace_metadata('state.tmp','state.json')
            self.assertEqual(replace.call_count, 2)
            replace.reset_mock()
            replace.side_effect = denied
            with self.assertRaises(PermissionError):
                publication.replace_metadata('state.tmp','state.json')
            self.assertEqual(replace.call_count, 4)
            replace.reset_mock()
            replace.side_effect = FileNotFoundError()
            with self.assertRaises(FileNotFoundError):
                publication.replace_metadata('state.tmp','state.json')
            self.assertEqual(replace.call_count, 1)

    def test_reconcile_preserves_failed_candidate_and_retries_with_new_stage(self):
        self.definition['steps'][1].update(operation='edge_fillet',inputs={'source':'basis'},parameters={})
        app=Mock()
        def opened(filename):
            doc=Mock(FullName=filename)
            def partial_save():
                Path(filename).write_bytes(b'partial fixture')
                raise OSError('save reply failed')
            doc.Save.side_effect=partial_save
            return doc
        app.Documents.Open.side_effect=opened
        with patch.object(runtime.cad_execution.cad_session,'connect',return_value=app), \
             patch.object(runtime.cad_execution.edge_fillet,'create',return_value={'volume_mm3':1}):
            folder,state=runtime.start(self.definition,{},self.root)
        execution=state['executions'][-1]
        candidate=folder/(execution['output_stem']+'.CATPart')
        self.assertEqual(candidate.read_bytes(),b'partial fixture')
        upstream=copy.deepcopy(state['outputs']);attempts=copy.deepcopy(state['attempts'])
        with self.assertRaisesRegex(ValueError,'document saving'):runtime.retry(folder,state['revision'])
        self.assertEqual(runtime.execution_recovery_report(folder,state)['available_command'],'reconcile')
        self.assertNotIn('resolution',execution)
        reconciled=runtime.reconcile(folder,state['revision'])
        self.assertEqual(reconciled['outputs'],upstream)
        self.assertEqual(reconciled['attempts'],attempts)
        self.assertEqual(reconciled['executions'][-1]['phase'],'failed')
        self.assertEqual(reconciled['executions'][-1]['resolution']['files'][0]['actual_sha256'],runtime.digest(candidate))
        report=runtime.execution_recovery_report(folder,reconciled)
        self.assertFalse(report['reconciliation_required'])
        self.assertEqual(report['available_command'],'retry')
        self.assertIn('显式重试',report['results'][0]['next_action'])
        with self.assertRaisesRegex(ValueError,'Stale'):runtime.reconcile(folder,state['revision'])
        def good_open(filename):
            doc=Mock(FullName=filename)
            doc.Save.side_effect=lambda:Path(filename).write_bytes(b'completed fixture')
            return doc
        app.Documents.Open.side_effect=good_open
        with patch.object(runtime.cad_execution.cad_session,'connect',return_value=app), \
             patch.object(runtime.cad_execution.edge_fillet,'create',return_value={'volume_mm3':1}):
            finished=runtime.retry(folder,reconciled['revision'])
        self.assertEqual(finished['status'],'completed')
        self.assertEqual(candidate.read_bytes(),b'partial fixture')
        self.assertNotEqual(finished['executions'][-1]['output_stem'],execution['output_stem'])
        self.assertEqual(finished['outputs']['basis'],upstream['basis'])

    def test_reconcile_rejects_unknown_effects_and_changed_upstream_without_publishing(self):
        for mutation in ('native','document','in_flight','scope','external','saved_without_document','upstream'):
            with self.subTest(mutation=mutation):
                folder,state=self.failed_run()
                failed=state['executions'][-1]
                if mutation=='native':failed['native_command']={'status':'unresolved'}
                elif mutation=='document':failed['documents']=[{'id':'unclosed','phase':'acquisition_unknown'}]
                elif mutation=='in_flight':failed['phase']='in_flight'
                elif mutation=='scope':failed.pop('effect_scope',None)
                elif mutation=='external':failed['saves']=[{'file':'../outside.CATPart'}]
                elif mutation=='saved_without_document':failed['saves']=[{'file':failed['output_stem']+'.CATPart'}]
                else:(folder/state['outputs']['basis']['file']).write_bytes(b'changed upstream')
                runtime.publish(folder,state)
                before=(folder/'state.json').read_bytes()
                self.assertIsNone(runtime.execution_recovery_report(folder,state)['available_command'])
                with self.assertRaises(ValueError):runtime.reconcile(folder,state['revision'])
                self.assertEqual((folder/'state.json').read_bytes(),before)

    def test_recovery_report_observes_candidate_without_adopting_or_reading_external_file(self):
        folder,state=self.failed_run()
        failed=state['executions'][-1]
        candidate=folder/(failed['output_stem']+'.CATPart');candidate.write_bytes(b'partial CAD')
        external=self.root/'external.CATPart';external.write_bytes(b'do not inspect')
        failed['saves']=[{'file':candidate.name,'phase':'verified','sha256':'0'*64},
                         {'file':'../external.CATPart','phase':'started'}]
        before=copy.deepcopy(state);persisted=(folder/'state.json').read_bytes()
        report=runtime.execution_recovery_report(folder,state)
        records={record['file']:record for record in report['files']}
        self.assertFalse(records[candidate.name]['registered_output'])
        self.assertFalse(records[candidate.name]['matches_recorded_hash'])
        self.assertEqual(records['../external.CATPart']['status'],'outside_run')
        self.assertNotIn('actual_sha256',records['../external.CATPart'])
        self.assertTrue(report['reconciliation_required'])
        self.assertEqual(state,before)
        self.assertEqual((folder/'state.json').read_bytes(),persisted)

    def test_recovery_report_distinguishes_missing_saved_candidate_and_completed_run(self):
        folder,state=runtime.start(self.definition,{},self.root)
        self.assertIsNone(runtime.execution_recovery_report(folder,state))
        state['status']='execution_error'
        state['executions'][-1].update(phase='failed',failed_phase='returned',
                                      saves=[{'file':'missing.CATPart','phase':'returned'}])
        report=runtime.execution_recovery_report(folder,state)
        self.assertEqual(next(r for r in report['files'] if r['file']=='missing.CATPart')['status'],'missing')
        self.assertTrue(report['reconciliation_required'])

    def test_unresolved_native_command_blocks_replay_even_after_owned_copy_closed(self):
        error=RuntimeError('native result unknown')
        error.cad_native_command={'command':'fixture command','status':'unresolved'}
        self.definition['steps'][1].update(operation='edge_fillet',inputs={'source':'basis'},parameters={})
        app=Mock()
        app.Documents.Open.side_effect=lambda filename:Mock(FullName=filename)
        with patch.object(runtime.cad_execution.cad_session,'connect',return_value=app), \
             patch.object(runtime.cad_execution.edge_fillet,'create',side_effect=error):
            folder,state=runtime.start(self.definition,{},self.root)
        record=state['executions'][-1]
        self.assertEqual(record['documents'][-1]['phase'],'closed')
        self.assertEqual(record['effect_scope'],'isolated_stage_v1')
        with self.assertRaisesRegex(ValueError,'native command result'):
            runtime.retry(folder,state['revision'])

    def test_unclassified_failure_is_not_assumed_safe(self):
        with patch.object(runtime.cad_execution,'execute',side_effect=RuntimeError('unknown origin')):
            folder,state=runtime.start(self.definition,{},self.root)
        before=(folder/'state.json').read_bytes()
        with self.assertRaisesRegex(ValueError,'audited effect scope'):
            runtime.retry(folder,state['revision'])
        self.assertEqual((folder/'state.json').read_bytes(),before)

    def test_unsaved_owned_copy_failure_can_rebuild_from_unchanged_upstream(self):
        self.definition['steps'][1].update(operation='edge_fillet',inputs={'source':'basis'},parameters={})
        app=Mock();documents=[]
        def opened(filename):
            doc=Mock(FullName=filename)
            doc.Save.side_effect=lambda:Path(filename).write_bytes(b'updated test geometry')
            documents.append(doc)
            return doc
        app.Documents.Open.side_effect=opened
        with patch.object(runtime.cad_execution.cad_session,'connect',return_value=app), \
             patch.object(runtime.cad_execution.edge_fillet,'create',side_effect=ValueError('geometry failed')):
            folder,state=runtime.start(self.definition,{},self.root)
        upstream=dict(state['outputs']['basis'])
        failed=state['executions'][-1]
        self.assertEqual(failed['effect_scope'],'isolated_stage_v1')
        self.assertEqual(failed['documents'][-1]['phase'],'closed')
        self.assertNotIn('saves',failed)
        documents[0].Save.assert_not_called()
        with patch.object(runtime.cad_execution.cad_session,'connect',return_value=app), \
             patch.object(runtime.cad_execution.edge_fillet,'create',return_value={'volume_mm3':1}):
            result=runtime.retry(folder,state['revision'])
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['outputs']['basis'],upstream)
        self.assertEqual(runtime.digest(folder/upstream['file']),upstream['sha256'])
        self.assertNotEqual(documents[0].FullName,documents[1].FullName)
        for doc in documents:doc.Close.assert_called_once()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        first=runtime.read(Path(__file__).parent/'fixtures/steering_baffle_flow.json')['steps'][0]
        second=copy.deepcopy(first);second.update(id='second',output='second_basis',inputs={'upstream':'basis'})
        self.definition={'steps':[first,second],'parameters':{},'max_attempts':3}
        self.solve=runtime.cad_execution.datum.solve

    def failed_run(self):
        calls=0
        def fail_second(parameters):
            nonlocal calls
            calls+=1
            if calls==2:raise RuntimeError('injected environment failure')
            return self.solve(parameters)
        with patch.object(runtime.cad_execution.datum,'solve',side_effect=fail_second):
            folder,state=runtime.start(self.definition,{},self.root)
        self.assertEqual(state['status'],'execution_error')
        self.assertEqual(state['completed'],['datum'])
        return folder,state

    def test_same_run_retains_completed_assets(self):
        folder,state=self.failed_run();original=dict(state['outputs']['basis'])
        state=runtime.retry(folder,state['revision'])
        self.assertEqual(state['status'],'completed')
        self.assertEqual(state['outputs']['basis'],original)
        self.assertEqual(state['recovery']['execute'],['second'])
        self.assertEqual(len(state['attempts']),2)
        self.assertTrue(any(e.get('event')=='execution_error' for e in state['events']))
        self.assertTrue(any(e.get('event')=='technical_retry' for e in state['events']))
        self.assertEqual([e['phase'] for e in state['executions']],
                         ['output_registered','failed','output_registered'])
        self.assertEqual(state['executions'][1]['failed_phase'],'in_flight')
        self.assertNotEqual(state['executions'][1]['id'],state['executions'][2]['id'])

    def test_execution_intent_is_on_disk_before_call_and_survives_interruption(self):
        class Interrupted(BaseException):pass
        def interrupt(folder,step,parameters,inputs,path):
            persisted=runtime.read(folder/'state.json')
            record=persisted['executions'][-1]
            self.assertEqual(record['phase'],'in_flight')
            self.assertEqual(record['step'],step['id'])
            self.assertEqual(record['parameters'],parameters)
            self.assertEqual(record['inputs'],inputs)
            self.assertEqual(record['output_stem'],path.name)
            raise Interrupted()
        with patch.object(runtime.cad_execution,'execute',side_effect=interrupt):
            with self.assertRaises(Interrupted):runtime.start(self.definition,{},self.root)
        state=runtime.read(next(self.root.glob('steering-*/state.json')))
        self.assertEqual(state['executions'][-1]['phase'],'in_flight')
        self.assertEqual(state['completed'],[])

    def test_returned_file_missing_records_registration_failure(self):
        def missing(folder,step,parameters,inputs,path):
            return path.with_suffix('.CATPart'),{}
        with patch.object(runtime.cad_execution,'execute',side_effect=missing):
            folder,state=runtime.start(self.definition,{},self.root)
        record=runtime.read(folder/'state.json')['executions'][-1]
        self.assertEqual(record['phase'],'failed')
        self.assertEqual(record['failed_phase'],'returned')
        self.assertTrue(record['file'].endswith('.CATPart'))
        self.assertEqual(state['completed'],[])
        self.assertEqual(state['outputs'],{})
        before=(folder/'state.json').read_bytes()
        with self.assertRaisesRegex(ValueError,'reconciliation'):
            runtime.retry(folder,state['revision'])
        self.assertEqual((folder/'state.json').read_bytes(),before)

    def test_cleanup_failure_and_unverified_ownership_block_retry_and_parameter_resume(self):
        for cleanup_status in ('close_failed','ownership_unverified'):
            with self.subTest(cleanup_status=cleanup_status):
                error=RuntimeError('construction failed')
                error.cad_cleanup=[{'document':'test','status':cleanup_status}]
                with patch.object(runtime.cad_execution,'execute',side_effect=error):
                    folder,state=runtime.start(self.definition,{},self.root)
                before=(folder/'state.json').read_bytes()
                with patch.object(runtime.cad_execution,'execute') as execute:
                    for continuation in (lambda:runtime.retry(folder,state['revision']),
                                         lambda:runtime.resume(folder,state['revision'],{'size':1})):
                        with self.assertRaisesRegex(ValueError,'reconciliation'):
                            continuation()
                    execute.assert_not_called()
                self.assertEqual((folder/'state.json').read_bytes(),before)

    def test_interrupted_execution_cannot_be_bypassed_by_parameter_resume(self):
        class Interrupted(BaseException):pass
        with patch.object(runtime.cad_execution,'execute',side_effect=Interrupted()):
            with self.assertRaises(Interrupted):runtime.start(self.definition,{},self.root)
        folder=next(self.root.glob('steering-*'));state=runtime.read(folder/'state.json')
        before=(folder/'state.json').read_bytes()
        with patch.object(runtime.cad_execution,'execute') as execute:
            with self.assertRaisesRegex(ValueError,'reconciliation'):
                runtime.resume(folder,state['revision'],{'size':1})
            execute.assert_not_called()
        self.assertEqual((folder/'state.json').read_bytes(),before)

    def test_input_selection_retry_cannot_bypass_cleanup_failure(self):
        error=runtime.input_assets.InputSelectionError('A','wrong input')
        error.cad_cleanup=[{'document':'test','status':'close_failed'}]
        with patch.object(runtime.cad_execution,'execute',side_effect=error):
            folder,state=runtime.start(self.definition,{},self.root)
        before=(folder/'state.json').read_bytes()
        with patch.object(runtime,'load_inputs') as load:
            with self.assertRaisesRegex(ValueError,'reconciliation'):
                runtime.retry_inputs(folder,state['revision'])
            load.assert_not_called()
        self.assertEqual((folder/'state.json').read_bytes(),before)

    def test_registered_output_matches_execution_receipt(self):
        folder,state=runtime.start(self.definition,{},self.root)
        for record,step in zip(state['executions'],self.definition['steps']):
            output=state['outputs'][step['output']]
            self.assertEqual(record['phase'],'output_registered')
            self.assertEqual(record['file'],output['file'])
            self.assertEqual(record['sha256'],output['sha256'])
        self.assertEqual(state['executions'][1]['inputs']['upstream'],state['outputs']['basis'])

    def test_repeated_faults_exhaust_original_budget(self):
        folder,state=self.failed_run()
        with patch.object(runtime.cad_execution.datum,'solve',side_effect=RuntimeError('still unavailable')):
            for _ in range(2):state=runtime.retry(folder,state['revision'])
            self.assertEqual(len(state['attempts']),3)
            before=(folder/'state.json').read_bytes()
            with self.assertRaisesRegex(ValueError,'budget'):runtime.retry(folder,state['revision'])
            self.assertEqual((folder/'state.json').read_bytes(),before)

    def test_stale_revision_code_change_or_modified_asset_rejected(self):
        folder,state=self.failed_run()
        with self.assertRaisesRegex(ValueError,'revision'):runtime.retry(folder,state['revision']-1)
        with patch.object(runtime,'execution_signature',return_value='different'):
            with self.assertRaisesRegex(ValueError,'code version'):runtime.retry(folder,state['revision'])
        (folder/state['outputs']['basis']['file']).write_text('edited',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'asset changed'):runtime.retry(folder,state['revision'])

    def test_completed_run_cannot_use_technical_retry(self):
        folder,state=runtime.start(self.definition,{},self.root)
        with self.assertRaisesRegex(ValueError,'execution_error'):runtime.retry(folder,state['revision'])

    def test_input_selection_failure_is_correctable_without_completed_geometry(self):
        error=runtime.input_assets.InputSelectionError('A面','需要曲面，实际选择了点')
        with patch.object(runtime.cad_execution,'execute',side_effect=error):
            folder,state=runtime.start(self.definition,{},self.root)
        self.assertEqual(state['status'],'needs_input')
        self.assertEqual(state['completed'],[])
        self.assertEqual(state['outputs'],{})
        self.assertNotIn('pending_confirmation',state)
        self.assertEqual(state['input_issues'][0]['binding'],'A面')
        self.assertEqual(runtime.read(folder/'state.json')['status'],'needs_input')
        with self.assertRaisesRegex(ValueError,'execution_error'):
            runtime.retry(folder,state['revision'])

    def test_changed_flow_cannot_reuse_checkpoint(self):
        folder,state=self.failed_run()
        state['flow']['steps'][1]['parameters']['bottom_point']=[0,0,50]
        (folder/'state.json').write_text(json.dumps(state),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'Flow version'):runtime.retry(folder,state['revision'])


if __name__=='__main__':unittest.main()
