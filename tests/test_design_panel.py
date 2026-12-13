import hashlib
import copy
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ai_cad.application import Application
from ai_cad.server import create_server
from clients.cli import call
from clients import plugin_panel as panel


class InputSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        step = json.loads((Path(__file__).parent/'fixtures/steering_baffle_flow.json').read_text(encoding='utf-8'))['steps'][0]
        self.assets = []
        external = {}
        for identity, roles in [('source', ['A面', '管柱轴线']), ('envelope', ['switch_envelope'])]:
            path = self.root/(identity+'.CATPart'); path.write_bytes(identity.encode()); self.assets.append(str(path))
            external[identity] = {'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'objects': dict.fromkeys(roles, [])}
        self.app = Application(self.root/'service', {'sample': {'steps': [step], 'parameters': {}, 'max_attempts': 3, 'external_objects': external}})
        self.addCleanup(self.app.close)

    def test_multifile_http_roles_and_primary_do_not_depend_on_file_order(self):
        server = create_server(self.app, 'x'*32)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        connection = {'url': 'http://127.0.0.1:'+str(server.server_port), 'token': 'x'*32}
        result = call(connection, 'POST', '/input-selection', {'workflow': 'sample', 'files': self.assets[::-1]})
        self.assertTrue(result['ready']); self.assertEqual(result['primary_input'], 'source')
        self.assertEqual(result['files'][0]['roles'], ['开关包络'])
        self.assertEqual(set(result['input_paths']), {'source', 'envelope'})

    def test_unknown_input_never_uses_registered_default(self):
        unknown = self.root/'new.CATPart'; unknown.write_bytes(b'new geometry')
        result = self.app.select_inputs({'workflow': 'sample', 'files': [str(unknown), self.assets[1]]})
        self.assertFalse(result['ready']); self.assertNotIn('source', result['input_paths'])
        self.assertEqual(result['files'][0]['status'], 'needs_binding')
        self.assertTrue(any('新件' in issue for issue in result['issues']))

    def test_duplicate_roles_are_ambiguous_but_same_file_is_deduplicated(self):
        result = self.app.select_inputs({'workflow': 'sample', 'files': self.assets + [self.assets[0]]})
        self.assertTrue(result['ready']); self.assertEqual(len(result['files']), 2)
        duplicate = self.root/'duplicate.CATPart'; duplicate.write_bytes(Path(self.assets[0]).read_bytes())
        self.assertFalse(self.app.select_inputs({'workflow': 'sample', 'files': self.assets + [str(duplicate)]})['ready'])


class PanelInteractionTests(unittest.TestCase):
    def test_trial_rejection_preserves_paused_task_but_timeout_requires_reconciliation(self):
        from io import BytesIO
        from urllib.error import HTTPError
        with tempfile.TemporaryDirectory() as temp:
            client=panel.TaskClient({}, {}, Path(temp)/'journal.json')
            client.snapshot={'state':{'status':'waiting_parameter'}}
            client.record={'request_id':'prior','task_id':'task','binding':{},'pending':False}
            error=HTTPError('http://localhost',400,'invalid',{},BytesIO(b'{"error":"invalid ratio"}'))
            with patch.object(panel,'call',side_effect=error),self.assertRaisesRegex(ValueError,'invalid ratio'):
                client.submit('resume',expected_revision=4,parameter_changes={'nine_cut_2':-1})
            restored=panel.TaskClient({}, {}, client.journal)
            self.assertEqual(restored.record,client.record)
            self.assertEqual(client.record['request_id'],'prior')
            with patch.object(panel,'call',side_effect=TimeoutError),self.assertRaises(TimeoutError):
                client.submit('resume',expected_revision=4,parameter_changes={'nine_cut_2':0.7})
            self.assertTrue(client.record['pending'])

    def test_input_failure_allows_new_task_but_not_continue_or_parameter_change(self):
        flags = panel.action_states('ai', {'state': {'status': 'needs_input'}})
        self.assertTrue(flags['start'])
        self.assertFalse(flags['continue'])
        self.assertFalse(flags['change'])

    def test_stage_actions_do_not_allow_continue_after_failure_or_during_execution(self):
        snapshot = {'state': {'status': 'check_failed', 'pending_confirmation': {'fingerprint': 'old'}}}
        self.assertFalse(panel.action_states('ai', snapshot)['continue'])
        self.assertTrue(panel.action_states('ai', snapshot)['change'])
        self.assertFalse(panel.action_states('demo', snapshot)['change'])
        snapshot['state']['status'] = 'waiting_confirmation'
        self.assertTrue(panel.action_states('ai', snapshot)['continue'])
        self.assertFalse(any(panel.action_states('ai', snapshot, pending=True).values()))

    def test_report_is_readable_and_preserves_unimplemented_status(self):
        final = panel.report_text([{'step': {'id': 'switch_clearance'},
                                    'output': {'measurements': {'minimum_distance_mm': 0.0}}}])
        self.assertIn('0.0 mm', final)
        self.assertIn('待判定', final)
        self.assertIn('接触和穿透', final)
        text = panel.report_text([{'ds_status': 'not_evaluated', 'results': [
            {'name': '区域拔模', 'status': 'not_implemented', 'reason': '区域未明确'},
            {'name': '厚度', 'passed': False, 'actual': 9, 'value': 8.4}]}])
        for value in ('未评价', '区域拔模：待实现', '区域未明确', '厚度：未通过', '实测：9', '要求：8.4'):
            self.assertIn(value, text)

    def test_group_counts_never_become_a_boolean_verdict(self):
        from ai_cad.steering_wheel.checks import engineering_report
        report = engineering_report({'run_id': 'test', 'revision': 1, 'outputs': {},
                                     'flow': {'engineering_checks': ['Q04', 'Q06'], 'steps': []}})
        for count in (0, 1):
            with self.subTest(count=count):
                text = panel.report_text([{**report, 'passed': count, 'not_executed': 2-count}])
                self.assertIn(f'工程组 2 项，通过 {count}', text)
                self.assertIn('工程检查：未评价', text)
                self.assertIn('数值容差 1e-06 mm', text)
                self.assertNotIn('检查结论：', text)
                self.assertNotIn('工序检查：', text)

    def test_ds_verdict_matches_panel_and_readable_exports(self):
        from io import BytesIO
        from openpyxl import load_workbook
        from pypdf import PdfReader
        from ai_cad.engineering_report import render_html
        from ai_cad.report_files import pdf, workbook
        from ai_cad.steering_wheel.checks import engineering_report
        report = engineering_report({'run_id': 'test', 'revision': 1, 'outputs': {},
                                     'flow': {'engineering_checks': ['Q06'], 'steps': []}})
        book = load_workbook(BytesIO(workbook(report, 'data.json')), read_only=True)
        try:
            cells = ' '.join(str(v) for sheet in book for row in sheet.values for v in row)
        finally:
            book.close()
        pages = PdfReader(BytesIO(pdf(report, 'data.json'))).pages
        for text in (panel.report_text([report]), render_html(report, 'data.json'),
                     cells, ''.join(page.extract_text() for page in pages)):
            self.assertIn('未评价', text)
            self.assertIn('未执行', text)
            self.assertNotIn('not_evaluated', text)
        self.assertEqual(report['ds_status'], 'not_evaluated')

    def test_step_verdict_requires_boolean_and_preserves_missing_results(self):
        text = panel.report_text([{'step':'a', 'passed':True}, {'step':'b', 'passed':False},
                                  {'step':'c', 'results':[{'name':'测量缺失'}]}])
        self.assertEqual(text.count('工序检查：通过'), 1)
        self.assertEqual(text.count('工序检查：未通过'), 1)
        self.assertIn('测量缺失：未评价', text)

    def test_confirmation_report_does_not_dump_internal_step_configuration(self):
        text = panel.report_text([{'step': {'id': 'stage', 'parameters': {'private_name': 1}},
                                  'checks': [{'id': 'length', 'actual': 10, 'passed': True}]}])
        self.assertNotIn('private_name', text)
        self.assertIn('length：通过', text)

    def test_notice_tracks_available_stage_actions_in_both_languages(self):
        state = dict(run_id='a', revision=2, status='waiting_confirmation', pending_confirmation={'step':'rim'})
        scoped = dict(state,pending_confirmation={'step':'origin','scope':'sample_trial'})
        for mode in ('ai','demo'):
            notice = panel.stage_notice(mode,scoped,[])
            self.assertIn('本次只确认样件试验',notice)
            self.assertIn('Sample trial only',notice)
        demo = panel.stage_notice('demo', state, [])
        self.assertIn('继续下一步', demo)
        self.assertIn('To approve', demo)
        self.assertNotIn('按意见重新执行', demo)
        state.update(status='check_failed', check={'id':'Q04.offset_1'})
        self.assertNotIn('按意见重新执行', panel.stage_notice('demo', state, []))
        self.assertNotIn('fixed sample thickness', panel.stage_notice('ai', state, []))
        offer = dict(kind='rule_recovery', run_id='a', revision=2)
        self.assertNotIn('fixed sample thickness', panel.stage_notice('ai', state, [dict(offer,revision=1)]))
        self.assertIn('fixed sample thickness', panel.stage_notice('ai', state, [offer]))
        state.update(attempt_budget={'remaining':0})
        notice = panel.stage_notice('ai', state, [])
        self.assertIn('No retries remain', notice)
        self.assertNotIn('按意见重新执行', notice)
        issue = dict(kind='report_export', run_id='a', revision=2, status='write_failed', reason='文件被占用')
        notice = panel.stage_notice('ai', state, [issue])
        self.assertIn('Export failed', notice)
        self.assertIn('重新导出报告', notice)
        self.assertNotIn('No retries', notice)

    def test_real_tk_three_actions_and_stage_popup_never_auto_confirms(self):
        self.exercise_panel()

    def test_tk_reconcile_then_retry_requires_two_distinct_clicks(self):
        self.exercise_panel(technical_failure=True)

    def test_recovery_uses_only_matching_report_and_never_enables_parameter_changes(self):
        state={'run_id':'current','revision':8,'status':'execution_error'}
        report={'kind':'execution_recovery','run_id':'current','revision':8,'available_command':'reconcile'}
        for mode in ('ai','demo'):
            for action in ('retry','reconcile'):
                current={**report,'available_command':action}
                flags=panel.action_states(mode,{'state':state},reports=[current])
                self.assertEqual(flags,{'start':False,'continue':True,'change':False})
                self.assertEqual(panel.recovery_action(state,[current]),action)
                self.assertFalse(panel.action_states(mode,{'state':state},pending=True,reports=[current])['continue'])
            for invalid in ({'revision':7},{'run_id':'other'},{'available_command':'confirm'},{'available_command':None}):
                self.assertFalse(any(panel.action_states(mode,{'state':state},reports=[{**report,**invalid}]).values()))

    def test_reconnect_reads_original_task_before_enabling_panel_without_post(self):
        import gc
        import tkinter as tk
        from tkinter import ttk
        for kind in ('demo','ai','ready','failed'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                connection = {'url':'http://127.0.0.1:1'}
                (root/'connection.json').write_text(json.dumps(connection))
                binding = {'pid':123}
                journal = root/(panel.journal_identity(binding,connection)+'.json')
                journal.write_text(json.dumps(dict(task_id='task', request_id='last', binding=binding,
                                                   panel_mode='demo' if kind=='demo' else 'ai',pending=False)))
                request = dict(binding=binding,proposal_id='edit',task_id='task')
                if kind in ('ready','failed'):
                    journal.with_suffix('.proposal.json').write_text(json.dumps(dict(request=request)))
                report = dict(run_id='run',step=dict(id='rim_finish'))
                digest = hashlib.sha256(json.dumps(report,sort_keys=True,indent=2).encode()).hexdigest()
                state = dict(status='waiting_confirmation',run_id='run',revision=174,completed=['rim_finish'],
                             flow=dict(external_objects=dict(a=dict(path='A.CATPart',objects={'A面':[]}),
                                                             b=dict(path='Switch.CATPart',objects={'switch_envelope':[]}))),
                             pending_confirmation=dict(step='rim_finish',fingerprint=digest))
                calls = []
                def transport(connection,method,route,*args):
                    calls.append((method,route))
                    return {'/capabilities':['reference_generated_armature'],
                            '/proposals/edit':dict(id='edit',request=request,status=kind,
                                                   proposal=dict(decision='propose',reason='试验建议')),
                            '/receipts/last':dict(task_id='task', request_id='last',phase='returned'),
                            '/tasks/task/review':dict(task_id='task',state=state,reports=[report])}[route]
                def widgets(parent):
                    yield parent
                    for child in parent.winfo_children():
                        yield from widgets(child)
                def loop(window):
                    window.withdraw()
                    try:
                        deadline = time.monotonic()+3
                        while time.monotonic()<deadline:
                            window.update()
                            if any(isinstance(w,tk.Toplevel) for w in widgets(window)):
                                break
                            time.sleep(.01)
                        buttons = {w.cget('text'):w for w in widgets(window) if isinstance(w,ttk.Button)}
                        buttons['返回任务'].invoke()
                        self.assertFalse(buttons['继续下一步'].instate(['disabled']))
                        self.assertTrue(buttons['开始任务'].instate(['disabled']))
                        self.assertEqual(bool(buttons['按意见重新执行'].winfo_manager()),kind!='demo')
                        table = next(w for w in widgets(window) if isinstance(w,ttk.Treeview))
                        self.assertEqual([tuple(table.item(i,'values')) for i in table.get_children()],
                                         [('A.CATPart','A面'),('Switch.CATPart','开关包络')])
                    finally:
                        window.destroy()
                argv=['panel','--connection',str(root/'connection.json'),'--pid','123','--journals',folder]
                with patch('sys.argv',argv),patch.object(panel,'call',side_effect=transport),patch.object(tk.Tk,'mainloop',loop):
                    panel.main()
                gc.collect()
                self.assertEqual(calls[-2:],[('GET','/receipts/last'),('GET','/tasks/task/review')])
                self.assertTrue(all(method=='GET' for method,_ in calls))

    def test_new_input_selection_chain_reaches_proposal_with_all_geometry_bindings(self):
        self.exercise_panel('complete')

    def test_cancelled_or_stale_selection_never_submits_a_task(self):
        for outcome in ('cancel_guides', 'cancel_spokes', 'cancel_sections',
                        'stale_guides', 'stale_sections', 'section_error'):
            with self.subTest(outcome=outcome):
                self.exercise_panel(outcome)

    def test_resume_cancelled_selection_rechecks_pool_and_skips_confirmed_groups(self):
        for stage in ('guides','spokes','sections'):
            with self.subTest(stage=stage):
                self.exercise_panel('cancel_'+stage, resume='same')
        self.exercise_panel('cancel_sections', resume='reordered')
        self.exercise_panel('cancel_sections', resume='stale')

    def exercise_panel(self, outcome=None, technical_failure=False, resume=None):
        import tkinter as tk
        from tkinter import ttk
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); connection = root/'connection.json'; connection.write_text(json.dumps({'url': 'http://127.0.0.1:1'}))
            client = Mock(record={}, proposal_record=None, proposal_snapshot=None, snapshot=None)
            state = {'status': 'waiting_confirmation', 'run_id': 'run', 'revision': 2, 'completed': ['one'],
                     'pending_confirmation': {'fingerprint': 'report'}}
            snapshot = {'workflow': 'reference_generated_armature', 'state': state}
            if technical_failure:
                state.pop('pending_confirmation')
                state['status']='execution_error'
                def submit(command,expected_revision):
                    if command=='reconcile' and expected_revision==2:
                        state['revision']=3
                    elif command=='retry' and expected_revision==3:
                        state.update(status='waiting_confirmation',revision=4,pending_confirmation={'fingerprint':'new'})
                    else: raise AssertionError('Unexpected recovery action')
                    client.record['pending']=True
                    return {'phase':'accepted'}
                client.submit.side_effect=submit
            def propose(**kwargs):
                client.proposal_snapshot = {'id': 'p', 'status': 'ready', 'proposal': {'decision': 'propose', 'reason': '按要求构建'}}
                return {'proposal': client.proposal_snapshot}
            def accept(*args):
                client.record = {'task_id': 'task', 'pending': True}
                client.proposal_snapshot = {'id': 'p', 'status': 'accepted'}
                return {'proposal': client.proposal_snapshot}
            def refresh():
                client.record['pending'] = False; client.snapshot = snapshot
                return {**snapshot, 'reports': transport(None,'GET','/reports/task')}
            client.propose.side_effect = propose; client.review_proposal.side_effect = accept; client.refresh.side_effect = refresh
            roles = [f'Section{clock}Source{i}' for clock in ('12', '6') for i in range(1, 6)]
            candidates = [{'length_mm': i+1, 'samples_mm': [[i, j, 0] for j in range(7)]} for i in range(10)]
            guides = dict(zip(('twelve', 'nine', 'six'), ([candidates[i]] for i in range(3))))
            spokes = {name: {'edges': candidates[i:i+2], 'anchor_endpoints':
                      [{'edge': 0, 'endpoint': 0}, {'edge': 1, 'endpoint': 1}]}
                      for name, i in [('middle', 0), ('baffle', 2)]}
            sections = dict(zip(roles, candidates))
            entered = {key: threading.Event() for key in ('guides', 'sections')}
            released = {key: threading.Event() for key in entered}
            self.addCleanup(lambda: [event.set() for event in released.values()])
            def wait_for_ui(key):
                entered[key].set()
                if not released[key].wait(5): raise RuntimeError('UI did not release '+key)
            picked = []
            reads = []
            def choose(parent, curves, **options):
                if options.get('sections') or options.get('spoke_boundaries'):
                    self.assertEqual(options['guides'], guides)
                key = 'sections' if options.get('sections') else 'spokes' if options.get('spoke_boundaries') else 'guides'
                picked.append(key)
                if outcome != 'cancel_'+key or picked.count(key)>1:
                    groups = {'guides': ('twelve','nine','six'), 'spokes': ('middle','baffle'), 'sections': ('sections',)}
                    for group in groups[key]:
                        options['review'][group] = {'method':'manual','pool':len(curves),'choices':[]}
                return None if outcome == 'cancel_'+key and picked.count(key)==1 else copy.deepcopy({'guides': guides, 'spokes': spokes, 'sections': sections}[key])
            def transport(conn, method, route, payload=None, **options):
                if route == '/capabilities': return {'reference_generated_armature': {}}
                if route == '/input-selection': return {'ready': False, 'files': [{'path': str(root/'A.CATPart'), 'name': 'A.CATPart', 'roles': []}], 'issues': ['需要角色绑定'], 'input_paths': {}, 'primary_input': None}
                if route == '/input-catalog':
                    if 'surface' in payload:
                        self.assertEqual(payload['design_inputs']['bindings']['A面']['object_path'],
                                         payload['surface']['object_path'])
                        self.assertEqual(set(payload['design_inputs']), {'sources','bindings'})
                        reads.append('surface')
                        wait_for_ui('guides')
                        surface = {**payload['surface'], 'candidates': candidates}
                        if len(reads)>1 and resume=='reordered':
                            surface['candidates'] = list(reversed(candidates))
                        if outcome == 'stale_guides' or (len(reads)>1 and resume=='stale'):
                            surface['sha256'] = 'b'*64
                        return {'surface_edges': surface, 'spoke_boundaries': True, 'section_roles': roles}
                    if 'sections' in payload:
                        wait_for_ui('sections')
                        if outcome == 'section_error': raise RuntimeError('Intersection could not be created')
                        frozen = copy.deepcopy(payload['sections'])
                        if outcome == 'stale_sections': frozen['sources']['new']['sha256'] = 'b'*64
                        return {'section_curves': {'input_snapshot': frozen, 'roles': roles, 'candidates': candidates}}
                    return {'sources': {'new': {'path': str(root/'A.CATPart'), 'sha256': 'a'*64}}, 'objects': [{'file': 'A.CATPart', 'label': '输入 / 外形', 'source': 'new', 'object_path': [{'collection': 'HybridShapes', 'name': '外形'}]}], 'roles': {'A面': 'surface'}, 'issues': [], 'guide_roles': ['twelve', 'nine', 'six'] if outcome else []}
                if route.startswith('/reports/') and state['status']=='execution_error':
                    return [{'kind':'execution_recovery','run_id':'run','revision':state['revision'],
                             'available_command':'reconcile' if state['revision']==2 else 'retry',
                             'scope':'fixture','results':[]}]
                if route.startswith('/reports/'): return [{'results': [{'id': 'sample', 'passed': True}]}]
                self.fail('Unexpected route: '+route)
            def widgets(widget):
                result = [widget]
                for child in widget.winfo_children(): result.extend(widgets(child))
                return result
            def loop(window):
                window.withdraw()
                def wait(predicate):
                    deadline = time.monotonic()+4
                    while time.monotonic()<deadline:
                        window.update()
                        if predicate(): return
                        time.sleep(.01)
                    self.fail('Tk interaction timed out')
                def button(label): return next(w for w in widgets(window) if isinstance(w, ttk.Button) and w.cget('text') == label)
                try:
                    wait(lambda: str(button('添加文件（多选）').cget('state')) == 'normal')
                    texts = [str(w.cget('text')) for w in widgets(window) if isinstance(w, (ttk.Button, ttk.Label))]
                    self.assertFalse(any('JSON' in text or 'switch_environment' in text or '登记流程' in text for text in texts))
                    radio = next(w for w in widgets(window) if isinstance(w, ttk.Radiobutton) and w.cget('text') == '流程演示（临时）')
                    radio.invoke(); window.update()
                    self.assertFalse(button('按意见重新执行').winfo_manager())
                    next(w for w in widgets(window) if isinstance(w, ttk.Radiobutton) and w.cget('text') == 'AI驱动设计').invoke()
                    button('添加文件（多选）').invoke()
                    wait(lambda: str(button('选择对象角色').cget('state')) == 'normal')
                    self.assertEqual(str(button('开始任务').cget('state')), 'disabled')
                    button('选择对象角色').invoke()
                    wait(lambda: any(isinstance(w, tk.Toplevel) and w.title() == '选择设计输入对象' for w in widgets(window)))
                    selector = next(w for w in widgets(window) if isinstance(w, ttk.Combobox))
                    selector.current(0)
                    next(w for w in widgets(window) if isinstance(w, ttk.Checkbutton) and '毫米' in w.cget('text')).invoke()
                    button('使用所选对象').invoke()
                    if outcome:
                        wait(lambda: entered['guides'].is_set())
                        self.assertEqual(str(button('开始任务').cget('state')), 'disabled')
                        self.assertEqual(str(button('添加文件（多选）').cget('state')), 'disabled')
                        client.propose.assert_not_called()
                        released['guides'].set()
                        if outcome not in ('cancel_guides', 'cancel_spokes', 'stale_guides'):
                            wait(lambda: entered['sections'].is_set())
                            self.assertEqual(str(button('开始任务').cget('state')), 'disabled')
                            client.propose.assert_not_called()
                            released['sections'].set()
                        if outcome != 'complete':
                            wait(lambda: str(button('选择对象角色').cget('state')) == 'normal')
                            self.assertEqual(str(button('开始任务').cget('state')), 'disabled')
                            button('开始任务').invoke(); window.update()
                            client.propose.assert_not_called(); client.submit.assert_not_called()
                            client.review_proposal.assert_not_called()
                            if not resume: return
                            before = list(picked)
                            released['sections'].set()
                            with patch('tkinter.messagebox.askyesnocancel',side_effect=[None,True]):
                                button('选择对象角色').invoke()
                                self.assertEqual(reads,['surface'])
                                button('选择对象角色').invoke()
                            wait(lambda: len(reads)==2 and str(button('选择对象角色').cget('state'))=='normal')
                            if resume=='stale':
                                self.assertEqual(before,picked)
                                self.assertEqual(str(button('开始任务').cget('state')), 'disabled')
                                client.propose.assert_not_called()
                                return
                            order = ['guides','spokes','sections']
                            remaining = order if resume=='reordered' else order[order.index(before[-1]):]
                            self.assertEqual(picked,before+remaining)
                    wait(lambda: str(button('开始任务').cget('state')) == 'normal')
                    self.assertTrue(any(isinstance(w, ttk.Label) and w.cget('text') == '设计输入已就绪，可以开始任务。'
                                        for w in widgets(window)))
                    button('移除所选').invoke()
                    self.assertEqual(str(button('开始任务').cget('state')), 'normal')
                    prompt = next(w for w in widgets(window) if isinstance(w, tk.Text) and str(w.cget('state')) == 'normal')
                    prompt.insert('1.0', '构建方向盘')
                    button('开始任务').invoke()
                    wait(lambda: any(isinstance(w, tk.Toplevel) and w.title() == '阶段检查报告' for w in widgets(window)))
                    self.assertTrue(any(isinstance(w, ttk.Label) and 'Read report' in w.cget('text')
                                        for w in widgets(window)))
                    client.review_proposal.assert_called_once()
                    sent = client.propose.call_args.kwargs
                    self.assertIn('design_inputs', sent)
                    self.assertNotIn('input_paths', sent)
                    self.assertEqual(sent['design_inputs']['bindings']['A面']['source'], 'new')
                    if outcome:
                        self.assertEqual(set(sent['design_inputs']['selection_review']),
                                         {'twelve','nine','six','middle','baffle','sections'})
                        for name, expected in [('guide_selections', guides), ('spoke_selections', spokes), ('section_selections', sections)]:
                            self.assertEqual(sent['design_inputs'][name], expected)
                    client.confirm.assert_not_called()
                    button('返回任务').invoke(); window.update()
                    client.confirm.assert_not_called()
                    if technical_failure:
                        client.submit.assert_not_called()
                        for i,label in enumerate(('核对并保留失败文件','按原参数重试')):
                            button(label).invoke()
                            wait(lambda: any(isinstance(w, tk.Toplevel) and w.title() == '阶段检查报告' for w in widgets(window)))
                            button('返回任务').invoke(); window.update()
                            self.assertEqual(client.submit.call_count,i+1)
                            client.confirm.assert_not_called()
                        self.assertEqual(client.propose.call_count,1)
                    self.assertEqual(str(button('继续下一步').cget('state')), 'normal')
                    client.confirm.return_value = {'phase': 'accepted'}
                    button('继续下一步').invoke()
                    wait(lambda: client.confirm.called)
                    client.confirm.assert_called_once_with('plugin-user-stage-confirmation')
                finally:
                    for event in released.values(): event.set()
                    window.destroy()
            argv = ['panel', '--connection', str(connection), '--pid', '123', '--journals', str(root)]
            with patch('sys.argv', argv), patch.object(panel, 'TaskClient', return_value=client), patch.object(panel, 'call', side_effect=transport), patch.object(panel, 'choose_guides', side_effect=choose), patch('tkinter.filedialog.askopenfilenames', return_value=[str(root/'A.CATPart')]), patch.object(tk.Tk, 'mainloop', loop):
                panel.main()
            # 在主线程回收Tk回调闭包，避免后续CAD worker触发跨线程Tcl析构。
            import gc
            gc.collect()


if __name__ == '__main__': unittest.main()
