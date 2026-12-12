import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch, Mock
from ai_cad.steering_wheel import runtime


class RetryTests(unittest.TestCase):
    def test_late_edge_mismatch_preserves_upstream_and_disallows_same_selection_replay(self):
        def execute(folder,step,parameters,inputs,path):
            if step['id']=='datum':
                path.write_bytes(b'original')
                return path,{}
            error = runtime.input_assets.InputSelectionError('辐板段切除第 2 条边','没有匹配边')
            error.cad_cleanup=[{'document':'test','status':'closed'}]
            error.cad_document={'id':'test','phase':'closed'}
            raise error
        with patch.object(runtime.cad_execution,'execute',side_effect=execute) as dispatch:
            folder,state=runtime.start(self.definition,{},self.root)
            self.assertEqual(state['status'],'needs_input')
            self.assertEqual(state['input_issues'][0]['binding'],'辐板段切除第 2 条边')
            self.assertEqual(state['completed'],['datum'])
            self.assertEqual((folder/state['outputs']['basis']['file']).read_bytes(),b'original')
            for retry in (runtime.retry_inputs,runtime.retry):
                with self.assertRaises(ValueError):
                    retry(folder,state['revision'])
            self.assertEqual(dispatch.call_count,2)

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

    def test_windows_write_denial_requires_reconciliation_before_fresh_copy(self):
        import win32file
        self.definition['steps'][1].update(operation='edge_fillet', inputs={'source': 'basis'}, parameters={})
        app = Mock()
        documents, failures = [], []

        def opened(filename):
            path = Path(filename)
            doc = Mock(FullName=filename)
            documents.append(doc)
            if len(documents) == 1:
                def denied_save():
                    handle = win32file.CreateFile(filename, win32file.GENERIC_READ, win32file.FILE_SHARE_READ,
                                                  None, win32file.OPEN_EXISTING, 0, None)
                    try:
                        writer = win32file.CreateFile(filename, win32file.GENERIC_WRITE, win32file.FILE_SHARE_READ,
                                                      None, win32file.OPEN_EXISTING, 0, None)
                        writer.Close()
                    except win32file.error as error:
                        failures.append(error.winerror)
                        raise
                    finally:
                        handle.Close()
                doc.Save.side_effect = denied_save
            else:
                doc.Save.side_effect = lambda: path.write_bytes(b'retried copy')
            return doc

        app.Documents.Open.side_effect = opened
        with patch.object(runtime.cad_execution.cad_session, 'connect', return_value=app), patch.object(
                runtime.cad_execution.edge_fillet, 'create', return_value={'volume_mm3': 1}) as create:
            folder, failed = runtime.start(self.definition, {}, self.root)
            self.assertEqual(failures, [32])  # ERROR_SHARING_VIOLATION
            self.assertEqual(failed['status'], 'execution_error')
            original = failed['outputs']['basis']
            candidate = Path(documents[0].FullName)
            self.assertEqual(runtime.digest(candidate), original['sha256'])
            with self.assertRaisesRegex(ValueError, 'reconciliation'):
                runtime.retry(folder, failed['revision'])
            checked = runtime.reconcile(folder, failed['revision'])
            self.assertEqual(checked['attempt_budget'], failed['attempt_budget'])
            self.assertEqual(create.call_count, 1)
            result = runtime.retry(folder, checked['revision'])
            self.assertEqual(create.call_count, 2)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['attempt_budget']['technical_retries'], 1)
        self.assertEqual(runtime.digest(candidate), original['sha256'])
        self.assertEqual(runtime.digest(folder/original['file']), original['sha256'])
        self.assertNotEqual(documents[1].FullName, documents[0].FullName)
        for doc in documents:
            doc.Save.assert_called_once()
            doc.Close.assert_called_once()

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

    def test_windows_state_replace_lock_after_output_registration_does_not_replay(self):
        import win32file
        from ai_cad import publication

        for release_on in (2, 5, None):
            with self.subTest(release_on=release_on), tempfile.TemporaryDirectory() as root:
                handle = None
                blocked = []
                replace = publication.os.replace

                def contend(src, dst):
                    nonlocal handle
                    # 在第一步已返回、正登记产物时禁止删除旧 state.json。
                    if Path(dst).name == 'state.json' and not blocked and runtime.read(src)['completed'] == ['datum']:
                        handle = win32file.CreateFile(str(dst), win32file.GENERIC_READ, win32file.FILE_SHARE_READ,
                                                      None, win32file.OPEN_EXISTING, 0, None)
                    if handle is not None and len(blocked)+1 == release_on:
                        handle.Close()
                        handle = None
                    try:
                        return replace(src, dst)
                    except PermissionError as error:
                        blocked.append(error.winerror)
                        raise

                try:
                    with patch.object(publication.os, 'replace', side_effect=contend), patch.object(
                            runtime.cad_execution.datum,'solve',wraps=self.solve) as solve, patch.object(
                            runtime.traceback,'print_exc'):
                        if release_on is None:
                            with self.assertRaises(PermissionError):
                                runtime.start(self.definition,{},root)
                            folder = next(Path(root).glob('steering-*'))
                            state = runtime.read(folder/'state.json')
                            self.assertEqual(state['status'],'running')
                            self.assertEqual(state['executions'][-1]['phase'],'returned')
                            report = runtime.execution_recovery_report(folder,state)
                            self.assertTrue(report['reconciliation_required'])
                            self.assertIsNone(report['available_command'])
                            self.assertEqual(solve.call_count,1)
                        else:
                            folder,state = runtime.start(self.definition,{},root)
                            if release_on == 5:
                                self.assertEqual(state['status'],'execution_error')
                                self.assertEqual(state['completed'],['datum'])
                                original = state['outputs']['basis']
                                state = runtime.retry(folder,state['revision'])
                                self.assertEqual(state['outputs']['basis'],original)
                            self.assertEqual(state['status'],'completed')
                            self.assertEqual(solve.call_count,2)
                            self.assertEqual(len(state['attempts']),1 if release_on==2 else 2)
                        self.assertEqual(len(blocked),release_on-1 if release_on else 8)
                        self.assertTrue(set(blocked) <= {5,32})
                finally:
                    if handle is not None:
                        handle.Close()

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
        self.assertEqual(state['status'],'execution_error')
        with patch.object(runtime,'load_inputs') as load:
            with self.assertRaisesRegex(ValueError,'reconciliation'):
                runtime.retry(folder,state['revision'])
            with self.assertRaisesRegex(ValueError,'initial inputs'):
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

    def test_technical_failure_cannot_be_bypassed_by_changing_design(self):
        self.definition['parameters'] = {'height': {'default': 0, 'min': 0, 'max': 10}}
        self.definition['steps'][1]['parameters']['bottom_point'][2] = {'parameter': 'height'}
        folder, state = self.failed_run()
        before = (folder/'state.json').read_bytes()
        with self.assertRaisesRegex(ValueError, 'Parameter change requires'):
            runtime.resume(folder, state['revision'], {'height': 1})
        self.assertEqual((folder/'state.json').read_bytes(), before)

    def test_three_shared_retries_preserve_upstream_and_stop_at_limit(self):
        from clients.plugin_panel import action_states
        from ai_cad.engineering_report import summary_lines
        self.definition.update(max_attempts=4, engineering_checks=['Q05'],
                               parameters={'height': {'default': 0, 'min': 0, 'max': 10}})
        self.definition['steps'][1]['parameters']['bottom_point'][2] = {'parameter': 'height'}
        folder, state = self.failed_run()
        basis = state['outputs']['basis']
        self.assertEqual(state['attempt_budget']['remaining'], 3)
        state = runtime.retry(folder, state['revision'])
        for height in (1, 2):
            state = runtime.resume(folder, state['revision'], {'height': height})
            self.assertEqual(state['status'], 'completed')
            self.assertEqual(state['outputs']['basis'], basis)
        self.assertEqual(state['attempt_budget'], {'retry_limit': 3, 'technical_retries': 1,
                                                   'parameter_retries': 2, 'remaining': 0})
        self.assertIn('改参重跑 2 次，剩余 0 次', ' '.join(summary_lines(state['engineering_report'])))
        self.assertFalse(action_states('ai', {'state': state})['change'])
        waiting = dict(state, status='waiting_confirmation', pending_confirmation={'step': 'second'})
        self.assertTrue(action_states('ai', {'state': waiting})['continue'])
        before = (folder/'state.json').read_bytes()
        with self.assertRaisesRegex(ValueError, 'budget'):
            runtime.resume(folder, state['revision'], {'height': 3})
        self.assertEqual((folder/'state.json').read_bytes(), before)
        self.assertEqual(runtime.digest(folder/basis['file']), basis['sha256'])

    def test_registered_flows_limit_retries_to_three_after_initial_attempt(self):
        definitions = list(Path(runtime.__file__).with_name('workflows').glob('reference_*_flow.json'))
        self.assertTrue(definitions)
        for path in definitions:
            self.assertEqual(runtime.read(path)['max_attempts'], 4, path)
        with self.assertRaisesRegex(ValueError, 'budget'):
            runtime.start(dict(self.definition, max_attempts=5), {}, self.root)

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
