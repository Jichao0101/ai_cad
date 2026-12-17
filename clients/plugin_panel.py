"""CAA客户端的非模态任务面板；只使用HTTP，不连接COM或编排CAD工序。"""
import argparse
import hashlib
import json
import queue
import threading
import uuid
from urllib.error import HTTPError
from pathlib import Path

if __package__:
    from .cli import call
    from .guide_selection import choose as choose_guides
else:
    from cli import call
    from guide_selection import choose as choose_guides


class TaskClient:
    """客户端日志仅保存请求身份，建模状态始终从服务读取。超时不重发。"""

    def __init__(self, connection, binding, journal):
        self.connection = connection
        self.binding = binding
        self.journal = Path(journal)
        self.record = json.loads(self.journal.read_text(encoding="utf-8")) if self.journal.exists() else {}
        if self.record and self.record["binding"] != binding:
            raise ValueError("Client journal belongs to another host/document")
        self.snapshot = None
        self.proposal_journal = self.journal.with_suffix('.proposal.json')
        self.proposal_record = json.loads(self.proposal_journal.read_text(encoding='utf-8')) if self.proposal_journal.exists() else None
        if self.proposal_record and self.proposal_record['request']['binding'] != binding:
            raise ValueError('Proposal journal belongs to another host/document')
        # 直接提交的确认、核对或重试接替此前提案。重新打开时只查询最新请求。
        if self.proposal_record and self.record.get('superseded_proposal') == self.proposal_record['request']['proposal_id']:
            self.proposal_record = None
        self.proposal_snapshot = None

    def _save_proposal(self):
        self.proposal_journal.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.proposal_journal.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.proposal_record, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(self.proposal_journal)

    def propose(self, **fields):
        if self.record.get('pending'):
            raise ValueError('Query current CAD request before proposing')
        if self.proposal_record and (not self.proposal_snapshot or self.proposal_snapshot['status'] in {'generating', 'ready', 'accepting', 'interrupted_unknown', 'execution_submission_unknown'}):
            raise ValueError('Query/review the current proposal before another proposal')
        request = {'proposal_id': uuid.uuid4().hex, 'binding': self.binding, **fields}
        self.proposal_record = {'request': request}
        self._save_proposal()  # 发送前只存请求身份；结果不明时查询，不再次调用模型。
        result = call(self.connection, 'POST', '/proposals', request)
        self.proposal_snapshot = result
        return {'proposal': result}

    def refresh_proposal(self):
        request = self.proposal_record['request']
        result = call(self.connection, 'GET', '/proposals/' + request['proposal_id'])
        if result.get('id') != request['proposal_id'] or result.get('request', {}).get('binding') != self.binding:
            raise ValueError('提案与当前宿主或请求不符。')
        if request.get('task_id') and (request['task_id'] != self.record.get('task_id')
                                       or request['task_id'] != result['request'].get('task_id')):
            raise ValueError('提案与当前任务不符。')
        if result['status'] == 'accepted' and (
                result['receipt'].get('request_id') != result['id']
                or result['receipt'].get('task_id') != request.get('task_id', result['id'])):
            raise ValueError('提案执行回执与当前任务不符。')
        self.proposal_snapshot = result
        if result['status'] == 'accepted':
            self.record = {'binding': self.binding, 'task_id': result['receipt']['task_id'],
                           'request_id': result['id'], 'pending': True, 'panel_mode': 'ai',
                           'request': result['execution_request']}
            self.journal.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.journal.with_suffix('.tmp')
            temporary.write_text(json.dumps(self.record, ensure_ascii=False, indent=2), encoding='utf-8')
            temporary.replace(self.journal)
        return {'proposal': result}

    def review_proposal(self, decision, feedback):
        if not self.proposal_snapshot or self.proposal_snapshot['status'] != 'ready':
            raise ValueError('Query a ready proposal first')
        review = {'proposal_id': self.proposal_snapshot['id'], 'decision': decision, 'feedback': feedback}
        self.proposal_record['review_request'] = review
        self._save_proposal()
        try:
            call(self.connection, 'POST', '/proposal-reviews', review)
        except HTTPError as error:
            if error.code != 409 or json.load(error).get('code') != 'stale_revision':
                raise
        return self.refresh_proposal()

    def repropose(self):
        if not self.proposal_snapshot or self.proposal_snapshot['status'] != 'rejected':
            raise ValueError('Reject with feedback before reproposing')
        fields = {k: v for k, v in self.proposal_record['request'].items() if k not in {'proposal_id', 'binding', 'previous_proposal'}}
        return self.propose(**fields, previous_proposal=self.proposal_snapshot['id'])

    def submit(self, command, **fields):
        if self.record.get("pending"):
            raise ValueError("Previous request outcome is unknown; query it before another submission")
        request = {"request_id": uuid.uuid4().hex, "command": command, **fields}
        if command == "start":
            request["binding"] = self.binding
        else:
            request["task_id"] = self.record["task_id"]
        prior = self.record
        previous = (self.proposal_record['request']['proposal_id'] if self.proposal_record
                    else self.record.get('superseded_proposal'))
        self.record = {"binding": self.binding, "task_id": request.get("task_id", request["request_id"]),
                       "request_id": request["request_id"], "pending": True, "request": request,
                       "panel_mode": "demo" if command == "start" else prior.get("panel_mode", "ai")}
        if previous:
            self.record['superseded_proposal'] = previous
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.journal.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.record, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.journal)
        # 请求ID在发送前落盘，网络错误后只能查询原回执，不自动重放修改。
        self.proposal_record = self.proposal_snapshot = None
        try:
            return call(self.connection, "POST", "/commands", request)
        except HTTPError as error:
            if error.code==400 and command=='resume' and (self.snapshot or {}).get('state',{}).get('status')=='waiting_parameter':
                # 服务在接单前拒绝试验参数，保留原任务供修正。网络超时仍先核对回执。
                reason=json.load(error).get('error')
                if not reason:
                    raise
                original=dict(prior)
                if previous:
                    original['superseded_proposal']=previous
                temporary.write_text(json.dumps(original,ensure_ascii=False,indent=2),encoding='utf-8')
                temporary.replace(self.journal)
                self.record=original
                raise ValueError(reason) from error
            if error.code != 409 or command == 'start' or json.load(error).get('code') != 'stale_revision':
                raise
            # 服务明确拒绝了旧版本，未发起 CAD 命令。恢复原回执，只查询当前阶段。
            original = {**prior, 'pending': True}
            if previous:
                original['superseded_proposal'] = previous
            temporary.write_text(json.dumps(original, ensure_ascii=False, indent=2), encoding='utf-8')
            temporary.replace(self.journal)
            self.record, self.snapshot = original, None
            return {'phase': 'stale_revision'}

    def refresh(self):
        record = self.record
        receipt = call(self.connection, "GET", "/receipts/" + record["request_id"])
        if (receipt.get('request_id') != record['request_id']
                or receipt.get('task_id') != record['task_id']):
            raise ValueError('执行回执与当前任务或请求不符。')
        if receipt['phase'] in {'accepted', 'running', 'interrupted_unknown'}:
            return {'receipt': receipt, 'state': None}
        if receipt['phase'] not in {'returned', 'rejected_or_failed'}:
            raise ValueError('请求结果未知，请核对原请求。')
        review = None
        if receipt['phase'] == 'returned':
            review = call(self.connection, 'GET', '/tasks/' + record['task_id'] + '/review')
            if review.get('task_id') != record['task_id'] or not isinstance(review.get('reports'), list):
                raise ValueError('阶段报告与请求不匹配。')
            state = review['state']
            if state and state.get('status') == 'waiting_confirmation':
                pending = state['pending_confirmation']
                if not any(r.get('run_id') == state['run_id'] and isinstance(r.get('step'), dict)
                           and r['step'].get('id') == pending['step'] and
                           hashlib.sha256(json.dumps(r, ensure_ascii=False, sort_keys=True, indent=2).encode()).hexdigest()
                           == pending['fingerprint'] for r in review['reports']):
                    raise ValueError('缺少与当前阶段匹配的确认报告。')
        if self.record is not record:
            raise ValueError('收到旧请求的查询结果，已忽略。')
        finished = {**record, 'pending': False}
        temporary = self.journal.with_suffix('.tmp')
        temporary.write_text(json.dumps(finished, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(self.journal)
        self.record, self.snapshot = finished, review
        return {'receipt': receipt, **(review or {'state': None})}

    def confirm(self, confirmed_by, *, width_change=None):
        if not self.snapshot or not self.snapshot["state"].get("pending_confirmation"):
            raise ValueError("No current confirmation report")
        state = self.snapshot["state"]
        return self.submit("confirm", expected_revision=state["revision"],
                           fingerprint=state["pending_confirmation"]["fingerprint"], confirmed_by=confirmed_by,
                           **({'width_change':width_change} if width_change else {}))


def role_choices(candidates, role):
    """同名特征排在前面，保留原对象标识，名称不作为几何判据。"""
    def matches(item):
        return item['object_path'][-1]['name'].strip().casefold() == role.strip().casefold()
    ordered = sorted(enumerate(candidates, 1), key=lambda pair: not matches(pair[1]))
    return [(('同名  ' if matches(item) else '') + f"{index}. {item['file']} / {item['label']}", item)
            for index, item in ordered]


def export_issue(state, reports):
    return next((r for r in reports if r.get('kind') == 'report_export' and r.get('status') == 'write_failed'
                 and r.get('run_id') == state.get('run_id') and r.get('revision') == state.get('revision')), None)


def display_issue(state, reports):
    return next((r for r in reports if r.get('kind') == 'stage_presentation'
                 and r.get('status') == 'display_failed' and r.get('run_id') == state.get('run_id')
                 and r.get('revision') == state.get('revision')), None)


def recovery_action(state, reports):
    if export_issue(state, reports):
        return 'republish'
    if display_issue(state, reports):
        return 'present'
    if state.get('status') != 'execution_error':
        return None
    for report in reports:
        if (report.get('kind') == 'execution_recovery' and report.get('run_id') == state['run_id']
                and report.get('revision') == state['revision']):
            action = report.get('available_command')
            return action if action in {'reconcile', 'retry'} else None


def action_states(mode, snapshot, pending=False, busy=False, proposal=None, reports=()):
    """界面动作由服务状态派生；不持有另一套建模状态。"""
    state = (snapshot or {}).get('state') or {}
    status = state.get('status')
    exhausted = (state.get('attempt_budget') or {}).get('remaining') == 0
    proposal_status = (proposal or {}).get('status')
    blocked = busy or pending or proposal_status in {'generating', 'accepting', 'interrupted_unknown', 'execution_submission_unknown'}
    if export_issue(state, reports) or display_issue(state, reports):
        return {'start':False, 'continue':not blocked, 'change':False}
    return {
        'start': not blocked and status in {None, 'completed', 'needs_input', 'waiting_parameter'} and proposal_status != 'ready',
        'continue': not blocked and ((status == 'waiting_confirmation' and bool(state.get('pending_confirmation')))
                                     or status == 'waiting_parameter' or bool(recovery_action(state, reports))),
        'change': not blocked and not exhausted and mode == 'ai' and (status in {'check_failed', 'waiting_confirmation', 'completed'} or proposal_status == 'ready'),
    }


def offers_rule_recovery(state, reports):
    return state.get('status') == 'check_failed' and any(
        r.get('kind') == 'rule_recovery' and r.get('run_id') == state['run_id']
        and r.get('revision') == state['revision'] for r in reports)


def stage_notice(mode, state, reports, proposal=None):
    """Derive both languages from the same task and recovery decisions as the buttons."""
    flags = action_states(mode, {'state': state}, proposal=proposal, reports=reports)
    status = state['status']
    remaining = (state.get('attempt_budget') or {}).get('remaining')
    issue = export_issue(state, reports)
    action = recovery_action(state, reports)
    if issue:
        zh = issue['reason'] + ' 请返回任务后重新导出报告。模型与确认状态保持不变。'
        en = 'Export failed. Return to the task and select 重新导出报告 to export again. The model and approvals stay unchanged.'
    elif action == 'present':
        zh = '阶段已保存，零件展示失败。请核对已打开的文档，返回任务后点“重新展示零件”。该操作只打开阶段零件，仍需另行确认。'
        en = 'The stage is saved. Check open documents and select 重新展示零件 to show the saved part without rebuilding or approving it.'
    elif status == 'completed':
        zh = '技术流程已完成。请阅读报告，核对尚待判定的工程项目。'
        en = 'The technical workflow is complete. Review the outstanding engineering checks. DS acceptance remains separate.'
    elif status == 'execution_error':
        if flags['continue'] and action == 'reconcile':
            zh = '构建已停止。阅读报告后点“核对并保留失败文件”。重试需要另行选择。'
            en = 'Build stopped. Review the report, then select 核对并保留失败文件 to retain the failed files. Retry is a separate action.'
        elif flags['continue'] and action == 'retry':
            zh = '请先排除技术故障，再点“按原参数重试”。已完成的上游阶段会保留。'
            en = 'Resolve the technical issue, then select 按原参数重试 to retry with the same parameters. Earlier stages are retained.'
        else:
            zh = '构建已停止。请阅读报告，核对执行记录和候选文件。'
            en = 'Build stopped. Review the execution log and candidate files before taking further action.'
    elif status == 'check_failed':
        zh = '检查未通过，任务已暂停。请阅读报告核对失败原因。'
        en = 'A check failed. The task is paused. Review the failure in the report.'
    else:
        zh = '本阶段已暂停。请阅读报告。'
        en = 'This stage is paused. Review the report.'
        if flags['continue']:
            zh += '确认结果后点“继续下一步”。'
            en += ' To approve this result, select 继续下一步.'
    if (status == 'waiting_confirmation' and not issue and action != 'present'
            and (state.get('pending_confirmation') or {}).get('scope') == 'sample_trial'):
        zh += '本次只确认样件试验。平台、冻结区域及整面镜像条件尚未验证。'
        en += ' Sample trial only. Platform, frozen regions and full-surface symmetry remain unverified.'
    if not issue and action != 'present' and status != 'completed':
        if remaining == 0:
            zh += '重试次数已用完。'
            en += ' No retries remain.'
        elif flags['change'] and status in ('waiting_confirmation', 'check_failed'):
            zh += '如需调整，请填写修改意见并点“按意见重新执行”。'
            en += ' To request a change, enter your feedback and select 按意见重新执行.'
            if offers_rule_recovery(state, reports) and (proposal or {}).get('status') != 'ready':
                zh += '也可清空意见，申请按样件固定厚度恢复。'
                en += ' Alternatively, clear the feedback to request recovery to the fixed sample thickness.'
    return zh + '\n\n' + en + '\n\n阅读报告 / Read report       返回任务 / Return to task'


def report_text(reports):
    """面向用户呈现检查结论；不要求理解JSON或内部请求协议。"""
    from ai_cad.engineering_report import summary_lines, observation_lines, status_label
    lines = ['阶段检查报告', '技术构造成功不代表完整DS验收。', '']
    for report in reports:
        if report.get('kind') == 'rule_recovery':
            continue
        if report.get('kind') == 'stage_presentation':
            lines.append('已保存的阶段零件未能展示。' + report['file'] + '。' + report['reason'])
        if report.get('kind') == 'report_export':
            lines.append('阶段文件未完整导出。' + report['reason'] + ' 重新导出不会重跑建模。')
        if report.get('kind') == 'execution_recovery':
            lines.extend(['执行结果核对', report['scope']])
        if report.get('kind') == 'engineering_checks' or 'ds_status' in report:
            lines.append('工程检查：' + status_label(report.get('ds_status')))
        if report.get('kind') == 'engineering_checks':
            lines.extend(summary_lines(report))
        if report.get('step'):
            step = report['step']
            lines.append('工序：' + str(step.get('id', '') if isinstance(step, dict) else step))
            if (isinstance(step, dict) and step.get('id') == 'switch_clearance'
                    and not any(o.get('step') == 'switch_clearance' for r in reports for o in r.get('observations', []))):
                measured = report['output']['measurements']
                lines.append('辐条组合与开关包络审阅')
                from ai_cad.steering_wheel.clearance import switch_observation
                observation = switch_observation(measured)
                if observation:
                    lines.extend(observation_lines([observation]))
                else:
                    lines.append('开关包络距离无有效读数，待判定。')
        # 工程汇总的 passed 是组数，只有工序检查返回布尔结论。
        if report.get('step') and isinstance(report.get('passed'), bool):
            lines.append('工序检查：' + ('通过' if report['passed'] else '未通过'))
        for item in report.get('results', report.get('checks', [])):
            title = item.get('name', item.get('id', '检查项'))
            status = item.get('status')
            if not status:
                value = item.get('passed')
                status = ('passed' if value else 'failed') if isinstance(value, bool) else 'not_evaluated'
            lines.append(str(title) + '：' + status_label(status))
            for key, label in [('actual', '实测'), ('value', '要求'), ('minimum', '下限'), ('maximum', '上限'),
                               ('criterion', '判据'), ('source', '依据'), ('reason', '说明'), ('next_action', '待处理')]:
                if item.get(key) is not None:
                    lines.append('  ' + label + '：' + str(item[key]))
            for rule in item.get('rule_results', []):
                lines.append('  ' + str(rule.get('name', rule.get('id', '子检查'))) + '：' + status_label(rule.get('status')))
                actual = str(rule['actual_mm'])+' mm' if rule.get('actual_mm') is not None else '未测量'
                delta = str(rule['deviation_mm'])+' mm' if rule.get('deviation_mm') is not None else '待测'
                lines.append(f"    实测 {actual}，目标 {rule.get('target_mm')} mm，偏差 {delta}，依据 {rule.get('source_cells','待明确')}")
                if rule.get('numerical_tolerance_mm') is not None:
                    lines.append(f"    数值容差 {rule['numerical_tolerance_mm']} mm")
            for evidence in item.get('final_profile_evidence', []):
                measured = evidence['measurement']
                value = measured.get('minimum_distance_mm')
                clock = {'Q04': '12', 'Q05': '6'}[item['id']]
                lines.append(f'  最终{clock}点轮廓到A面截线最小距离：' + ('未测全' if value is None else str(value)+' mm'))
                lines.append('    无向距离实测；包覆判定口径未定义，不代表DS通过。')
        if report.get('scope_gaps'):
            for gap in report['scope_gaps']:
                lines.append('未完成范围：' + (str(gap.get('subject', '')) + '；' + str(gap.get('reason', '')) if isinstance(gap, dict) else str(gap)))
        lines.append('')
    return '\n'.join(lines) if reports else '当前没有可读取的检查报告。'


def journal_identity(binding, connection):
    """只读同一安装、同一宿主生命周期及相同文档的记录。"""
    scope = connection.get('journal_scope')
    if scope:
        import win32api
        import win32process
        handle = win32api.OpenProcess(0x1000, False, binding['pid'])
        try:
            birth = win32process.GetProcessTimes(handle)['CreationTime'].timestamp()
        finally:
            handle.Close()
        key = [binding, scope, birth]
    else:
        key = [binding, connection['url']]
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:20]


def guidance_for(connection, value):
    """只读解释失败不能改变已收到的提交回执、报告或提案。"""
    if 'selection' in value:
        return value['selection'].get('guidance')
    proposal = value.get('proposal') or {}
    receipt = value.get('receipt') or {}
    if proposal.get('status') == 'ready':
        if proposal['proposal']['decision'] == 'stop' and not proposal.get('reason_code'):
            return None  # 模型直接要求澄清，保留其原始问题。
        ref = {'proposal_id': proposal['id']}
    elif value.get('state') and 'task_id' in value:
        ref = {'task_id': value['task_id'], 'revision': value['state']['revision']}
    elif receipt.get('phase') in {'interrupted_unknown', 'rejected_or_failed'}:
        ref = {'request_id': receipt['request_id']}
    else:
        return None
    try:
        return call(connection, 'POST', '/explanations', ref, timeout=16)
    except Exception:
        return {'source': 'fallback'}


def guidance_text(reply):
    if not reply or reply.get('source') != 'model':
        return ''
    return 'AI 解读 · ' + reply['explanation'] + '\n建议 · ' + reply['suggestion']


def main():
    import tkinter as tk
    from tkinter import ttk, filedialog
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--connection', type=Path, required=True)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--document')
    parser.add_argument('--journals', type=Path, required=True)
    args = parser.parse_args()
    connection = json.loads(args.connection.read_text(encoding='utf-8'))
    binding = {'pid': args.pid}
    if args.document:
        binding['document'] = args.document
    identity = journal_identity(binding, connection)
    client = TaskClient(connection, binding, args.journals / (identity + '.json'))
    window = tk.Tk(); window.title('AI CAD — 方向盘设计'); window.geometry('840x650'); window.minsize(720, 650)
    outer = ttk.Frame(window, padding=18); outer.pack(fill='both', expand=True)
    ttk.Label(outer, text='方向盘设计', font=('Microsoft YaHei UI', 16, 'bold')).pack(anchor='w')
    restoring = bool(client.record or client.proposal_record)
    mode = tk.StringVar(value='ai' if client.proposal_record else client.record.get('panel_mode','ai'))
    modes = ttk.Frame(outer); modes.pack(fill='x', pady=(12, 10))
    ttk.Label(modes, text='工作模式').pack(side='left', padx=(0, 16))
    mode_controls = []
    for title, value in [('流程演示（临时）', 'demo'), ('AI驱动设计', 'ai')]:
        button = ttk.Radiobutton(modes, text=title, value=value, variable=mode, command=lambda: update_controls())
        button.pack(side='left', padx=6); mode_controls.append(button)
    file_bar = ttk.Frame(outer); file_bar.pack(fill='x')
    ttk.Label(file_bar, text='设计输入').pack(side='left')
    files = ttk.Treeview(outer, columns=('file', 'roles'), show='headings', height=4, selectmode='extended')
    files.heading('file', text='文件'); files.heading('roles', text='用途 / 识别结果')
    files.column('file', width=330); files.column('roles', width=400)
    files.pack(fill='x', pady=(6, 4))
    input_note = tk.StringVar(value='选择A面、管柱、开关包络等设计文件，可一次选择多个。')
    ttk.Label(outer, textvariable=input_note, wraplength=780).pack(anchor='w')
    prompt_frame = ttk.Frame(outer); prompt_frame.pack(fill='x', pady=(12, 0))
    ttk.Label(prompt_frame, text='设计要求 / 本阶段修改意见').pack(anchor='w')
    prompt = tk.Text(prompt_frame, height=4, wrap='word', font=('Microsoft YaHei UI', 10))
    prompt.pack(fill='x', pady=(5, 0))
    advanced_open = tk.BooleanVar(value=False)
    advanced = ttk.Frame(outer)
    destination = tk.StringVar()
    def toggle_advanced():
        if advanced_open.get(): advanced.pack(fill='x', after=advanced_toggle, pady=4)
        else: advanced.pack_forget()
    advanced_toggle = ttk.Checkbutton(outer, text='高级设置', variable=advanced_open, command=toggle_advanced)
    advanced_toggle.pack(anchor='w', pady=(10, 0))
    ttk.Label(advanced, text='输出目录').pack(side='left')
    output_entry = ttk.Entry(advanced, textvariable=destination); output_entry.pack(side='left', fill='x', expand=True, padx=8)
    def choose_output():
        value = filedialog.askdirectory(parent=window, title='选择输出目录', mustexist=True)
        if value: destination.set(value)
    output_button = ttk.Button(advanced, text='选择', command=choose_output); output_button.pack(side='left')
    ttk.Label(outer, text='默认在A面文件旁的 AI_CAD_Output 中保存阶段产物和报告。').pack(anchor='w', pady=(4, 12))
    status = tk.StringVar(value='正在连接本机服务…')
    ttk.Label(outer, textvariable=status, wraplength=780).pack(anchor='w')
    history_bar = ttk.Frame(outer); history_bar.pack(fill='x', pady=(10, 4))
    ttk.Label(history_bar, text='阶段记录').pack(side='left')
    history = tk.Text(outer, height=6, wrap='word', state='disabled', font=('Microsoft YaHei UI', 10))
    buttons = ttk.Frame(outer); buttons.pack(side='bottom', fill='x', pady=(14, 0))
    history.pack(fill='both', expand=True)
    results = queue.Queue()
    busy = False; workflow = None; selected_paths = []; selection = None
    reports = []; noticed = set(); authorized_proposal = None; ready = False; recovery_query_used = False

    def append(text):
        history.config(state='normal'); history.insert('end', text + '\n'); history.see('end'); history.config(state='disabled')

    def read_report():
        dialog = tk.Toplevel(window); dialog.title('AI CAD — 检查报告'); dialog.geometry('780x620')
        text = tk.Text(dialog, wrap='word', font=('Microsoft YaHei UI', 10)); text.pack(fill='both', expand=True, padx=12, pady=12)
        state = client.snapshot['state']
        header = f"运行 {state['run_id']}  ·  版本 {state['revision']}\n"
        pending = state.get('pending_confirmation')
        if pending:
            header += f"待确认阶段 {pending.get('step', '')}  ·  报告指纹 {pending['fingerprint']}\n"
        text.insert('1.0', header + report_text(reports)); text.config(state='disabled')
        import os
        folder = Path(client.snapshot['runtime_root']) / state['run_id']
        bar = ttk.Frame(dialog)
        bar.pack(pady=(0, 12))
        def show(path):
            try:
                os.startfile(str(path))
            except OSError as exc:
                append('打开失败：' + str(exc))
        report = folder / f"engineering-checks-r{state['revision']}.html"
        if report.is_file():
            ttk.Button(bar, text='查看详细报告', command=lambda: show(report)).pack(side='left')
        ttk.Button(bar, text='打开组件目录', command=lambda: show(folder)).pack(side='left')
        ttk.Button(bar, text='关闭报告', command=dialog.destroy).pack(side='left')

    report_button = ttk.Button(history_bar, text='阅读检查报告', command=read_report)
    report_button.pack(side='right')

    def update_controls():
        flags = action_states(mode.get(), client.snapshot, client.record.get('pending', False), busy or not ready or restoring, client.proposal_snapshot, reports)
        action = recovery_action((client.snapshot or {}).get('state') or {}, reports)
        waiting = ((client.snapshot or {}).get('state') or {}).get('status') == 'waiting_parameter'
        task_buttons['continue'].config(text='填写本次试验值' if waiting and not action else {'republish':'重新导出报告','present':'重新展示零件','reconcile':'核对并保留失败文件','retry':'按原参数重试'}.get(action,'继续下一步'))
        for name, button in task_buttons.items():
            button.config(state='normal' if flags[name] and (name != 'start' or bool(selection and selection['ready'])) else 'disabled')
        editing = flags['start']
        for control in [add_button, remove_button, bind_button, output_entry, output_button, *mode_controls]:
            control.config(state='normal' if editing else 'disabled')
        if mode.get() == 'ai':
            if not prompt_frame.winfo_manager(): prompt_frame.pack(fill='x', pady=(12, 0), before=advanced_toggle)
        else: prompt_frame.pack_forget()
        if mode.get() == 'demo': task_buttons['change'].pack_forget()
        elif not task_buttons['change'].winfo_manager(): task_buttons['change'].pack(side='left', padx=(0, 12))
        prompt.config(state='normal' if not busy and not client.record.get('pending') else 'disabled')
        report_button.config(state='normal' if reports and not busy and not client.record.get('pending') else 'disabled')

    def launch(action):
        nonlocal busy
        if busy: return
        busy = True; update_controls()
        ai_mode = mode.get() == 'ai'
        def work():
            try:
                value = action()
                if ai_mode:
                    value = {**value, 'guidance': guidance_for(connection, value)}
                results.put((True, value))
            except Exception as error: results.put((False, str(error)))
        threading.Thread(target=work, daemon=True).start()

    def select_files():
        nonlocal selection
        selection = None
        for item in files.get_children(): files.delete(item)
        for number, path in enumerate(selected_paths):
            files.insert('', 'end', iid=str(number), values=(Path(path).name, '正在识别…'))
        if not selected_paths:
            input_note.set('请选择设计输入文件。')
            status.set('请选择设计输入，然后开始任务。')
            update_controls()
            return
        status.set('正在识别设计输入…')
        request = {'workflow': workflow, 'files': list(selected_paths)}
        if mode.get() == 'ai':
            request['explain'] = True
        launch(lambda: {'selection': call(connection, 'POST', '/input-selection', request, timeout=30)})

    def add_files():
        values = filedialog.askopenfilenames(parent=window, title='选择设计输入（支持多选）', filetypes=[('CATIA Part', '*.CATPart')])
        for value in values:
            if str(Path(value).resolve()).casefold() not in {str(Path(p).resolve()).casefold() for p in selected_paths}:
                selected_paths.append(value)
        if values: select_files()

    def remove_files():
        if not files.selection(): return
        for index in sorted((int(i) for i in files.selection()), reverse=True): selected_paths.pop(index)
        select_files()

    def read_surface():
        inputs = selection['design_inputs']
        surface = inputs['bindings']['A面']
        selection['ready'] = False
        request = {'workflow': workflow, 'files': list(selected_paths), 'binding': client.binding,
                   'design_inputs': {key:inputs[key] for key in ('sources','bindings')},
                   'surface': {**surface, 'sha256': inputs['sources'][surface['source']]['sha256']}}
        input_note.set('正在核对输入角色的几何类型并读取 A 面边候选。')
        launch(lambda: {'guide_catalog': call(connection, 'POST', '/input-catalog', request, timeout=120)})

    def pause_selection(stage):
        selection['ready'] = False
        selection['resume'] = stage
        input_note.set(stage + '未确认。点击“选择对象角色”可继续选区或重新绑定。')
        status.set('已保留本窗口内确认的选择，尚未提交任务。')

    def bind_files():
        if not selected_paths:
            status.set('请先选择设计输入文件。'); return
        if selection and selection.get('resume'):
            from tkinter import messagebox
            resume = messagebox.askyesnocancel('继续选区',
                '是否从“' + selection['resume'] + '”继续？选择“否”可重新绑定对象。', parent=window)
            if resume is None: return
            if resume:
                read_surface()
                return
        request = {'workflow': workflow, 'files': list(selected_paths), 'binding': client.binding}
        status.set('正在读取输入构造树，请等待…')
        launch(lambda: {'catalog': call(connection, 'POST', '/input-catalog', request, timeout=120)})

    def choose_roles(catalog):
        dialog = tk.Toplevel(window); dialog.title('选择设计输入对象'); dialog.transient(window); dialog.grab_set()
        ttk.Label(dialog, text='请为每个角色选择不同对象，可来自同一零件。同名特征优先展示，选边前核对几何类型。',
                  wraplength=740, padding=12).grid(row=0, column=0, columnspan=2, sticky='w')
        candidates = catalog['objects']
        choices = {}
        selectors = {}
        families = {'point': '点', 'curve': '曲线', 'surface': '曲面'}
        for row, (role, family) in enumerate(catalog['roles'].items(), 1):
            ttk.Label(dialog, text=role + '（' + families[family] + '）').grid(row=row, column=0, padx=12, pady=5, sticky='w')
            choices[role] = role_choices(candidates, role)
            combo = ttk.Combobox(dialog, values=[label for label, _ in choices[role]], state='readonly', width=85)
            combo.grid(row=row, column=1, padx=12, pady=5, sticky='ew'); selectors[role] = combo
        row = len(selectors) + 1
        common_coordinates = tk.BooleanVar(value=False)
        ttk.Checkbutton(dialog, text='这些输入以毫米为单位，且位于同一设计坐标系（不执行坐标变换）',
                        variable=common_coordinates).grid(row=row, column=0, columnspan=2, padx=12, pady=8, sticky='w')
        note = tk.StringVar(value='；'.join(catalog['issues']))
        ttk.Label(dialog, textvariable=note, wraplength=740).grid(row=row+1, column=0, columnspan=2, padx=12, sticky='w')

        def accept():
            nonlocal selection
            if not common_coordinates.get():
                note.set('请确认输入单位和共同坐标系。'); return
            if any(combo.current() < 0 for combo in selectors.values()):
                note.set('请为所有设计角色选择对象。'); return
            bindings = {role: {key: choices[role][combo.current()][1][key] for key in ('source', 'object_path')}
                        for role, combo in selectors.items()}
            assigned = {}
            for role, item in bindings.items():
                key = (item['source'], tuple((s['collection'], s['name']) for s in item['object_path']))
                if key in assigned:
                    note.set(f'“{assigned[key]}”与“{role}”选择了同一个对象，请分别选择。'); return
                assigned[key] = role
            used = {item['source'] for item in bindings.values()}
            if used != set(catalog['sources']):
                note.set('存在未使用的输入文件，请关闭此窗口并移除多余文件后重新选择。'); return
            sources = {key: {**value, 'unit': 'mm', 'coordinate_system': 'design_global'}
                       for key, value in catalog['sources'].items()}
            selection = {'ready': True, 'design_inputs': {'sources': sources, 'bindings': bindings}}
            for item in files.get_children(): files.delete(item)
            for index, (key, source) in enumerate(sources.items()):
                roles = [role for role, binding in bindings.items() if binding['source'] == key]
                files.insert('', 'end', iid=str(index), values=(Path(source['path']).name, '、'.join(roles)))
            input_note.set('对象角色已绑定，开始任务后校验几何并导入。')
            status.set('请确认选区。' if catalog.get('guide_roles') else '设计输入已就绪，可以开始任务。')
            dialog.destroy(); update_controls()
            if catalog.get('guide_roles'):
                read_surface()

        ttk.Button(dialog, text='使用所选对象', command=accept).grid(row=row+2, column=1, padx=12, pady=12, sticky='e')

    add_button = ttk.Button(file_bar, text='添加文件（多选）', command=add_files); add_button.pack(side='right')
    remove_button = ttk.Button(file_bar, text='移除所选', command=remove_files); remove_button.pack(side='right', padx=8)
    bind_button = ttk.Button(file_bar, text='选择对象角色', command=bind_files); bind_button.pack(side='right')

    def poll():
        if busy: window.after(300, poll); return
        launch(client.refresh)

    def poll_proposal():
        if busy: window.after(300, poll_proposal); return
        launch(client.refresh_proposal)

    def start():
        nonlocal authorized_proposal
        if not selection or not selection['ready']:
            status.set('请先补齐设计输入；新件需要完成角色绑定后才能构建。'); return
        fields = {'workflow': workflow}
        if 'design_inputs' in selection:
            fields['design_inputs'] = selection['design_inputs']
        else:
            fields['input_paths'] = dict(selection['input_paths'])
            if selection['primary_input']: fields['primary_input'] = selection['primary_input']
        if destination.get().strip(): fields['output_directory'] = destination.get().strip()
        if mode.get() == 'demo':
            status.set('正在启动流程演示…')
            launch(lambda: client.submit('start', parameters={}, **fields))
        else:
            requirement = prompt.get('1.0', 'end').strip()
            if not requirement: status.set('请输入设计要求。'); return
            authorized_proposal = 'new'
            status.set('正在解析设计要求…')
            launch(lambda: client.propose(requirement=requirement, **fields))

    def change():
        nonlocal authorized_proposal
        feedback = prompt.get('1.0', 'end').strip()
        state = (client.snapshot or {}).get('state') or {}
        guided = not feedback and offers_rule_recovery(state, reports)
        if guided:
            from tkinter import messagebox
            if client.proposal_snapshot and client.proposal_snapshot['status']=='ready':
                status.set('请填写具体意见以修订上次建议。'); return
            if not messagebox.askyesno('按检查报告恢复',
                    '仅允许按样件固定判据恢复一个参数并重新执行。依据不足时停止，阶段仍需确认。是否继续？\n\nRetry one parameter using the fixed sample rule? Insufficient evidence stops recovery. Stage approval is still required.',
                    parent=window):
                return
            feedback = '根据本次失败报告，选择有固定依据的单参数恢复方案。依据不足时停止。'
        if not feedback: status.set('请输入本阶段修改意见。'); return
        authorized_proposal = 'new'
        status.set('正在解析修改意见…')
        if client.proposal_snapshot and client.proposal_snapshot['status'] == 'ready':
            def revise():
                client.review_proposal('reject', feedback)
                if client.proposal_record['request'].get('rule_recovery'):
                    return client.propose(workflow=client.snapshot['workflow'],requirement=feedback,
                        task_id=client.record['task_id'],expected_revision=state['revision'])
                return client.repropose()
            launch(revise)
        else:
            state = client.snapshot['state']
            fields = {'workflow': client.snapshot['workflow'], 'requirement': feedback,
                      'task_id': client.record['task_id'], 'expected_revision': state['revision']}
            if guided: fields['rule_recovery'] = True
            launch(lambda: client.propose(**fields))

    def advance():
        state = client.snapshot['state']
        action = recovery_action(state, reports)
        if action:
            launch(lambda: client.submit(action, expected_revision=state['revision']))
        elif state['status'] == 'waiting_parameter':
            from tkinter import simpledialog
            pending = state['pending_parameter']
            value = simpledialog.askfloat('指定本次试验值',
                f"{pending['reason']}\n{pending['label']}（{pending['unit']}）\n确定后继续当前任务。取消则保持暂停。",
                parent=window)
            if value is not None:
                launch(lambda: client.submit('resume', expected_revision=state['revision'],
                                             parameter_changes={pending['parameter']:value}))
        elif state['status'] == 'waiting_confirmation':
            transition = state['pending_confirmation'].get('width_change')
            if transition:
                from tkinter import messagebox
                if not messagebox.askyesno('确认辐板宽度变化',
                        f"下一步将在副本中把辐板宽度从 {transition['before_mm']:g} mm 改为 "
                        f"{transition['after_mm']:g} mm，并调整圆角和拔模。\n"
                        "该值来自样件，仅用于本次试验。是否确认当前阶段并允许这项修改？",
                        default='no',parent=window):
                    status.set('已保留当前阶段，未授权修改辐板。')
                    return
            launch(lambda: client.confirm('plugin-user-stage-confirmation',
                                          **({'width_change':transition} if transition else {})))

    task_buttons = {}
    for name, title, action in [('start', '开始任务', start),
                                ('continue', '继续下一步', advance),
                                ('change', '按意见重新执行', change)]:
        button = ttk.Button(buttons, text=title, command=action); button.pack(side='left', padx=(0, 12)); task_buttons[name] = button

    def stage_popup(state, guidance):
        key = (state['run_id'], state['revision'])
        if key in noticed: return
        noticed.add(key)
        dialog = tk.Toplevel(window); dialog.title('阶段检查报告'); dialog.transient(window); dialog.grab_set()
        text = stage_notice(mode.get(), state, reports, client.proposal_snapshot)
        if guidance:
            text += '\n\n' + guidance
        ttk.Label(dialog, text=text, wraplength=430, padding=20).pack()
        ttk.Button(dialog, text='阅读报告', command=lambda: (dialog.destroy(), read_report())).pack(side='left', padx=20, pady=14)
        ttk.Button(dialog, text='返回任务', command=dialog.destroy).pack(side='right', padx=20, pady=14)
        # 关闭弹窗仅返回任务，绝不提交confirm。

    def receive():
        nonlocal busy, workflow, selection, reports, authorized_proposal, ready, recovery_query_used, restoring
        try: ok, value = results.get_nowait()
        except queue.Empty: window.after(100, receive); return
        busy = False
        reply = value.get('guidance') if ok else None
        guidance = guidance_text(reply)
        if reply and not guidance:
            append('AI 解读暂不可用，以下显示服务记录。')
        if guidance and 'proposal' not in value:
            append(guidance)
        if not ok:
            authorized_proposal = None
            status.set('操作未完成：' + value)
            append(status.get())
            # 超时只查询原请求一次；查询也失败时不创建新请求或无限重试。
            if client.record.get('pending') and not recovery_query_used:
                recovery_query_used = True
                window.after(1000, poll)
            elif client.proposal_record and not recovery_query_used:
                recovery_query_used = True
                window.after(1000, poll_proposal)
        elif 'capabilities' in value:
            workflow = 'reference_generated_armature' if 'reference_generated_armature' in value['capabilities'] else None
            ready = workflow is not None
            status.set('请选择设计输入，然后开始任务。' if ready else '服务未提供方向盘设计流程。')
            if restoring:
                status.set('正在核对已有任务和最新报告…')
                launch(client.refresh_proposal if client.proposal_record else client.refresh)
        elif 'guide_catalog' in value:
            catalog = value['guide_catalog']
            edges = catalog['surface_edges']
            resuming = selection.pop('resume', None)
            inputs = selection['design_inputs']
            binding = inputs['bindings']['A面']
            if (edges['source'] != binding['source'] or edges['object_path'] != binding['object_path']
                    or edges['sha256'] != inputs['sources'][binding['source']]['sha256']):
                selection['ready'] = False
                input_note.set('输入已变化，请重新选择对象角色。')
                update_controls(); window.after(100, receive); return
            # 选择记录中的候选序号只在同一候选池内有效。重新枚举不一致时从引导边重选。
            digest = hashlib.sha256(json.dumps([edges, catalog.get('spoke_boundaries'), catalog.get('section_roles')],
                                                sort_keys=True, allow_nan=False).encode()).hexdigest()
            if resuming and digest != selection.get('surface_digest'):
                for key in ('guide_selections','spoke_selections','selection_review'):
                    inputs.pop(key, None)
                input_note.set('候选已变化，请重新选择引导边和辐条边界。')
            selection['surface_digest'] = digest
            review = dict(inputs.get('selection_review', {}))
            chosen = inputs.get('guide_selections')
            if chosen is None:
                chosen = choose_guides(window, edges['candidates'], review=review)
            if chosen is not None:
                inputs['guide_selections'] = chosen
                if review: inputs['selection_review'] = dict(review)
                boundaries = inputs.get('spoke_selections', {})
                if catalog.get('spoke_boundaries') and not boundaries:
                    boundaries = choose_guides(window, edges['candidates'], spoke_boundaries=True, guides=chosen, review=review)
                if boundaries is None:
                    pause_selection('辐条切除选区')
                else:
                    if review: inputs['selection_review'] = review
                    if boundaries: inputs['spoke_selections'] = boundaries
                    if value['guide_catalog'].get('section_roles'):
                        selection['ready'] = False
                        request = {'workflow':workflow,'files':list(selected_paths),'binding':client.binding,
                                   'sections':{key:inputs[key] for key in ('sources','bindings')}}
                        input_note.set('正在按当前输入生成关联对称面并读取截交曲线，请稍候。')
                        launch(lambda: {'section_catalog':call(connection,'POST','/input-catalog',request,timeout=120)})
                    else:
                        selection['ready'] = True
                        input_note.set('输入对象与A面选区已确认。')
                        status.set('设计输入已就绪，可以开始任务。')
            else:
                pause_selection('轮圈引导边')
            update_controls()
        elif 'section_catalog' in value:
            curves = value['section_catalog']['section_curves']
            inputs = selection['design_inputs']
            frozen = curves['input_snapshot']
            if (any(frozen[key] != inputs[key] for key in ('sources','bindings'))
                    or curves['roles'] != [f'Section{clock}Source{i}' for clock in ('12','6') for i in range(1,6)]):
                selection['ready'] = False
                input_note.set('截交候选与当前输入不一致，请重新选择对象角色。')
                update_controls(); window.after(100,receive); return
            review = dict(inputs.get('selection_review', {}))
            chosen = choose_guides(window, curves['candidates'], sections=True,
                                   guides=inputs['guide_selections'], review=review)
            selection['ready'] = chosen is not None
            if chosen is not None:
                inputs['section_selections'] = chosen
                if review: inputs['selection_review'] = review
                input_note.set('输入对象、A面选边及截交曲线已确认。')
                status.set('设计输入已就绪，可以开始任务。')
            else:
                pause_selection('截交曲线')
            update_controls()
        elif 'catalog' in value:
            status.set('请选择各设计角色对应的对象。')
            choose_roles(value['catalog'])
        elif 'selection' in value:
            selection = value['selection']
            for item in files.get_children(): files.delete(item)
            for number, item in enumerate(selection['files']):
                files.insert('', 'end', iid=str(number), values=(item['name'], '、'.join(item['roles']) or '待绑定新件角色'))
            selected_paths[:] = [item['path'] for item in selection['files']]
            input_note.set('输入已识别。' if selection['ready'] else '；'.join(selection['issues']))
            status.set('设计输入已就绪，可以开始任务。' if selection['ready'] else '请补齐输入或选择对象角色。')
        elif 'proposal' in value:
            proposal = value['proposal']; state = proposal['status']
            if restoring and state in {'ready','failed','rejected'}:
                if client.proposal_record['request'].get('task_id'):
                    # 改参建议可能在面板退出期间生成。先取原任务的报告和预算，
                    # 不沿用关闭前的执行授权，也不自动拒绝尚未审阅的建议。
                    if state == 'ready':
                        append('未执行的设计建议：' + proposal['proposal'].get('reason','') + '。请按最新报告决定。')
                    else:
                        append('上次修改未执行，已返回原任务。')
                    launch(client.refresh)
                    window.after(100, receive)
                    return
                restoring = False
            if authorized_proposal == 'new': authorized_proposal = proposal['id']
            if state == 'generating': window.after(500, poll_proposal)
            elif state == 'ready':
                explanation = guidance or proposal['proposal'].get('reason', '')
                append(guidance or '设计决策：' + explanation)
                if 'baffle_thickness_mm' in proposal['proposal'].get('parameters', {}):
                    append(f"拟用辐板厚度 · {proposal['proposal']['parameters']['baffle_thickness_mm']:g} mm")
                if proposal['proposal']['decision'] == 'stop':
                    authorized_proposal = None
                    status.set('请根据上方解读补充设计意见。' if guidance else '需要补充说明：' + explanation)
                elif authorized_proposal == proposal['id']:
                    authorized_proposal = None
                    launch(lambda: client.review_proposal('accept', '用户通过开始任务/按意见重新执行授权本次参数决策；不代签阶段确认'))
                else:
                    status.set('恢复到尚未执行的设计建议；请填写意见并按意见重新执行。')
            elif state == 'stale_revision':
                authorized_proposal = None
                reports = []
                append('任务已更新，旧提案未执行。请核对最新报告后重新决定。')
                status.set('正在读取最新阶段…')
                window.after(500, poll)
            elif state == 'accepted':
                authorized_proposal = None; status.set('正在构建…'); window.after(500, poll)
            else:
                authorized_proposal = None; status.set('设计请求未执行：' + state)
                append('设计请求未执行，请核对模型配置或补充设计要求。')
        elif 'phase' in value:
            recovery_query_used = False
            if value['phase'] == 'stale_revision':
                reports = []
                append('其他请求已更新任务，旧操作未执行。请核对最新报告后再决定。')
                status.set('正在读取最新阶段…')
            else:
                status.set('任务已接纳，正在构建…')
            window.after(500, poll)
        else:
            state = value.get('state')
            reports = value.get('reports', [])
            if restoring and state:
                # 使用服务保留的运行快照只读回显，不自动把旧输入当作新建任务的选区。
                external = state.get('flow', {}).get('external_objects', {})
                for number, asset in enumerate(external.values()):
                    selected_paths.append(asset['path'])
                    roles = ['开关包络' if role == 'switch_envelope' else role for role in asset['objects']]
                    files.insert('', 'end', iid=str(number), values=(Path(asset['path']).name, '、'.join(roles)))
                input_note.set('已恢复任务输入。新建任务时请重新核对文件和选区。')
                restoring = False
            elif restoring and value.get('receipt',{}).get('phase') == 'rejected_or_failed':
                restoring = False
            if state:
                if state['status'] == 'needs_input':
                    selection = None
                    issues = '；'.join(item.get('message', '') for item in state.get('input_issues', []))
                    input_note.set(issues or '输入未通过校验，请重新选择文件或对象角色。')
                    if any(i.get('category')=='design_source' for i in state.get('input_issues', [])):
                        append('设计依据缺项 · ' + issues)
                    else:
                        append('请纠正设计输入后开始新任务：' + issues)
                if state['status'] == 'waiting_parameter':
                    pending = state['pending_parameter']
                    append(f"{pending['step']} · {pending['label']}（{pending['unit']}）。{pending['reason']}")
                titles = {'waiting_parameter':'等待指定本次试验值', 'waiting_confirmation': '阶段完成，等待确认', 'check_failed': '检查未通过，等待修改',
                          'completed': '流程完成', 'execution_error': '技术错误，已停止', 'needs_input': '输入校验未通过'}
                stage = 1
                target = (state.get('pending_parameter', {}).get('step') or state.get('pending_confirmation', {}).get('step') or state.get('failed_step')
                          or (state['completed'][-1] if state['status']=='completed' and state.get('completed')
                              else state.get('check', {}).get('step')))
                for step in state.get('flow', {}).get('steps', []):
                    if step['id'] == target: break
                    if step.get('requires_confirmation') and step['id'] in state.get('completed', []): stage += 1
                status.set('第 ' + str(stage) + ' 阶段：' + titles.get(state['status'], state['status']))
                key = (state['run_id'], state['revision'])
                issue = export_issue(state, reports)
                if issue:
                    status.set(issue['reason'] + ' 请重新导出报告。')
                elif display_issue(state, reports):
                    status.set('零件展示失败，请核对文档后重新展示。')
                    append(display_issue(state, reports)['reason'])
                elif value.get('receipt',{}).get('request',{}).get('command') == 'present':
                    append('零件已重新展示。阶段与确认状态保持不变。')
                    noticed.discard(key)
                elif value.get('receipt',{}).get('request',{}).get('command') == 'republish':
                    append('报告已重新导出。阶段与确认状态保持不变。')
                if key not in noticed:
                    append(status.get() + '；已完成 ' + str(len(state.get('completed', []))) + ' 项工序。')
                    if value.get('runtime_root'): append('产物目录：' + value['runtime_root'])
                if state['status'] in {'waiting_confirmation', 'check_failed', 'completed', 'execution_error'}:
                    stage_popup(state, guidance)
                elif state.get('error'): append(str(state['error']))
            else:
                phase = value['receipt']['phase']
                status.set('正在构建…' if phase in {'accepted', 'running'} else '任务停止：' + phase)
                if phase in {'accepted', 'running'}: window.after(1000, poll)
                elif value['receipt'].get('error'): append(str(value['receipt']['error']))
        update_controls()
        window.after(100, receive)

    update_controls()
    launch(lambda: {'capabilities': call(connection, 'GET', '/capabilities')})
    window.after(100, receive)
    window.mainloop()


if __name__ == '__main__':
    main()
