"""本机应用服务：登记流程与任务入口；运行状态仍由既有执行器拥有。"""
import copy
import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from ai_cad.publication import replace_metadata
from . import cad_session, interaction
from .steering_wheel import runtime, flow, checks


class StaleRevision(ValueError):
    """命令在创建回执和启动执行之前即被拒绝。"""

class BusyError(RuntimeError):
    pass


def save(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    replace_metadata(temporary, path)


def _publish_reports(folder, state, receipt):
    from .stage_artifacts import write_index, ReportWriteError
    record = dict(kind='report_export',run_id=state['run_id'],revision=state['revision'])
    try:
        write_index(folder, state)
    except ReportWriteError as error:
        record.update(status='write_failed', reason=str(error))
    else:
        record.update(status='published')
    receipt['report_export'] = record


def _present_stage(folder, state, receipt, *, previous=None):
    """展示已登记的最近零件。展示失败保留原工序和确认，不重复建模。"""
    if state['status'] not in {'waiting_confirmation', 'completed'}:
        return
    steps = {step['id']: step['output'] for step in state['flow']['steps']}
    records = (state['outputs'][steps[key]] for key in reversed(state['completed']))
    record = next((r for r in records if r['file'].lower().endswith('.catpart')), None)
    if previous and (not record or any(record[k] != previous[k] for k in ('file','sha256'))):
        raise ValueError('Stage no longer matches the failed presentation')
    if record is None:
        return
    path = (folder / record['file']).resolve()
    if path.parent != folder.resolve() or runtime.digest(path) != record['sha256']:
        raise ValueError("Presentation asset changed")
    review = dict(kind='stage_presentation', run_id=state['run_id'], revision=state['revision'],
                  file=record['file'], sha256=record['sha256'])
    try:
        result = runtime.cad_execution.present(path)
        if not result['up_to_date']:
            raise ValueError('零件需要更新，请核对当前文档。')
    except Exception as error:
        review.update(status='display_failed', reason=str(error))
    else:
        receipt['presentation'] = result
        review.update(status='displayed')
    if runtime.digest(path) != record['sha256']:
        raise ValueError("Presentation changed saved asset")
    receipt['stage_presentation'] = review


class Application:
    """一个服务独占一个串行worker。job是调用回执，state.json是建模事实。"""

    def __init__(self, root, workflows, connector_factory=None, worker_context=None, proposer=None, explainer=None):
        self.explainer = explainer
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.code_signature = runtime.execution_signature()
        self.workflows = copy.deepcopy(workflows)
        for definition in self.workflows.values():
            flow.ordered_steps(definition)
            for name, spec in definition['parameters'].items():
                flow.parameter_limits(name, spec)
        self.connector_factory = connector_factory or cad_session.bound_connector
        self.worker_context = worker_context
        self.guard = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ai-cad")
        self.active = None
        self.closed = False
        from .proposal_service import ProposalService
        self.proposals = ProposalService(self, proposer)
        # 回执的可重建索引，避免每次查看报告读取其他任务的输入和历史。
        self._report_exports = {}
        self._presentations = {}
        # 重启不自动重放：CAD外部效果可能已发生。
        for path in self.root.glob("*/receipt.json"):
            receipt = runtime.read(path)
            if receipt["phase"] in {"accepted", "running"}:
                if receipt.get('request',{}).get('command') == 'present':
                    receipt.update(phase='returned', error='展示中断，请核对已打开的文档。')
                elif receipt.get('request',{}).get('command') == 'republish':
                    # 重导出不接触 CAD，原始失败回执继续指向可恢复的版本。
                    receipt.update(phase='returned', error='报告导出中断，请核对原任务后重新导出。')
                else:
                    receipt.update(phase="interrupted_unknown", error="Service stopped; inspect CAD effects before continuing")
                save(path, receipt)
            self._index_receipt(receipt)

    def _index_receipt(self, receipt):
        display = receipt.get('stage_presentation')
        if display and receipt['phase'] == 'returned':
            key = receipt['task_id'], display['run_id'], display['revision']
            if self._presentations.get(key, {}).get('status') != 'displayed':
                self._presentations[key] = display.copy()
        record = receipt.get('report_export')
        if record and receipt['phase'] == 'returned':
            key = receipt['task_id'], record['run_id'], record['revision']
            # 同一版本只有导出失败后才可重导，重启扫描顺序不影响最终状态。
            if self._report_exports.get(key, {}).get('status') != 'published':
                self._report_exports[key] = record.copy()

    def _display_issue(self, task_id, state):
        record = self._presentations.get((task_id, state['run_id'], state['revision']))
        if record and record['status'] == 'display_failed':
            return record.copy()

    def _export_issue(self, task_id, state):
        record = self._report_exports.get((task_id,state['run_id'],state['revision']))
        if record and record['status'] == 'write_failed':
            return record.copy()

    def capabilities(self):
        return {name: {**flow.describe(definition),
                       'required_inputs': list(definition.get('external_objects', {}))}
                for name, definition in self.workflows.items()}

    def explain(self, request):
        """只接收引用。模型调用前后核对同一份服务端结果。"""
        def snapshot():
            if set(request) == {'proposal_id'}:
                record = self.proposals.inspect(request['proposal_id'])
                if record['status'] != 'ready':
                    raise StaleRevision('Proposal no longer ready')
                task = record['request'].get('task_id')
                if task and self.inspect(task)['state']['revision'] != record['state_revision']:
                    raise StaleRevision('Proposal version changed')
                return interaction.proposal_result(record)
            if set(request) == {'task_id', 'revision'}:
                review = self.review(request['task_id'])
                if not review['state'] or review['state']['revision'] != request['revision']:
                    raise StaleRevision('Task version changed')
                return interaction.stage_result(review)
            if set(request) == {'request_id'}:
                phase = self.receipt(request['request_id'])['phase']
                if phase in ('interrupted_unknown', 'rejected_or_failed'):
                    return dict(kind='receipt', status=phase, actions=['verify_state'])
            raise ValueError('Expected a settled result reference')

        outcome = snapshot()
        result = interaction.present(outcome, self.explainer)
        if snapshot() != outcome:
            raise StaleRevision('Result changed during explanation')
        return result

    def select_inputs(self, request):
        """多文件选择解析为已知语义角色；未知几何不默认为旧样件或按文件顺序猜测。"""
        request = dict(request)
        explain = request.pop('explain', False)
        if type(explain) is not bool or set(request) != {'workflow', 'files'} or request['workflow'] not in self.workflows:
            raise ValueError('Invalid input selection request')
        paths = request['files']
        if not isinstance(paths, list) or not paths or any(not isinstance(p, str) for p in paths):
            raise ValueError('请选择设计输入CATPart文件')
        external = self.workflows[request['workflow']].get('external_objects', {})
        locations, selected, issues = {}, [], []
        duplicate = False
        seen = set()
        for value in paths:
            source = Path(value)
            if not source.is_absolute() or source.suffix.lower() != '.catpart' or not source.is_file():
                raise ValueError('设计输入必须是存在的CATPart文件')
            source = source.resolve()
            if str(source).casefold() in seen:
                continue
            seen.add(str(source).casefold())
            digest = runtime.digest(source)
            roles = [name for name, spec in external.items() if spec['sha256'] == digest]
            labels = []
            for name in roles:
                labels.extend('开关包络' if role == 'switch_envelope' else role
                              for role in external[name].get('objects', {}))
                if name in locations:
                    duplicate = True
                    issues.append('同一输入角色对应多个文件，请移除重复副本：' + source.name)
                else:
                    locations[name] = str(source)
            if not roles:
                issues.append(source.name + '：新件尚未建立几何角色绑定，不能沿用参考件对象或参数构造。')
            selected.append({'path': str(source), 'name': source.name, 'roles': labels,
                             'status': 'recognized' if roles else 'needs_binding'})
        missing = [name for name in external if name not in locations]
        for name in missing:
            labels = [('开关包络' if role == 'switch_envelope' else role)
                      for role in external[name].get('objects', {})]
            issues.append('缺少设计输入：' + '、'.join(labels or ['未绑定输入']))
        primary = next((name for name, spec in external.items() if 'A面' in spec.get('objects', {})), None)
        if primary is None and len(external) == 1:
            primary = next(iter(external))
        if primary is None and external:
            issues.append('尚未定义A面主输入角色，无法确定默认输出位置')
        outcome = dict(kind='inputs', status='ready' if not issues else 'needs_input',
                       missing_roles=[role for name in missing for role in external[name].get('objects', {})],
                       needs_binding=any(item['status'] == 'needs_binding' for item in selected),
                       duplicate_roles=duplicate,
                       actions=['select_inputs'] if issues else ['describe_design'])
        return {'files': selected, 'input_paths': locations, 'primary_input': primary,
                **({'guidance': interaction.present(outcome, self.explainer)} if explain else {}),
                'issues': issues, 'ready': not issues,
                'scope': 'recognized sample bindings only; new geometry binding remains pending'}

    def input_catalog(self, request):
        """对象选择与建模共用串行worker；HTTP等待期间不允许第二个CAD任务。"""
        if (set(request) not in ({'workflow', 'files', 'binding'}, {'workflow', 'files', 'binding', 'surface'},
                                {'workflow', 'files', 'binding', 'sections'},
                                {'workflow', 'files', 'binding', 'surface', 'design_inputs'},
                                {'workflow', 'files', 'binding', 'surface', 'design_inputs', 'automatic'})
                or request['workflow'] not in self.workflows):
            raise ValueError('Invalid input catalog request')
        roles = self.workflows[request['workflow']].get('input_roles')
        if not roles:
            raise ValueError('Workflow does not declare input roles')
        files = request['files']
        if not isinstance(files, list) or not files:
            raise ValueError('请选择设计输入CATPart文件')
        paths = []
        for filename in files:
            if not isinstance(filename, str):
                raise ValueError('Invalid input path')
            path = Path(filename)
            if not path.is_absolute() or path.suffix.lower() != '.catpart' or not path.is_file():
                raise ValueError('设计输入必须是存在的CATPart文件')
            resolved = str(path.resolve())
            if resolved.casefold() not in {p.casefold() for p in paths}:
                paths.append(resolved)
        surface = request.get('surface')
        if 'surface' in request:
            if (not isinstance(surface, dict) or set(surface) != {'source', 'sha256', 'object_path'}
                    or not isinstance(surface['source'], str)
                    or surface['source'] not in {'source_' + str(i) for i in range(len(paths))}
                    or not isinstance(surface['sha256'], str) or len(surface['sha256']) != 64
                    or any(c not in '0123456789abcdef' for c in surface['sha256'])
                    or not isinstance(surface['object_path'], list) or not surface['object_path']):
                raise ValueError('Invalid surface catalog selection')
        preview = None
        if 'design_inputs' in request:
            from .input_bindings import snapshot
            supplied = request['design_inputs']
            if not isinstance(supplied, dict) or set(supplied) != {'sources', 'bindings'}:
                raise ValueError('需要完整的设计输入绑定')
            preview = snapshot(supplied['sources'], supplied['bindings'],
                               {name: spec['family'] for name, spec in roles.items()})
            from .steering_wheel.design_inputs import symmetry_spec
            preview['symmetry'] = symmetry_spec(self.workflows[request['workflow']])
            actual = {k: v['path'].casefold() for k, v in preview['sources'].items()}
            if actual != {f'source_{i}': path.casefold() for i, path in enumerate(paths)}:
                raise ValueError('设计输入文件与对象目录不一致')
            if surface != {**preview['bindings']['A面'], 'sha256': preview['sources'][surface['source']]['sha256']}:
                raise ValueError('选边曲面与已选 A 面不一致')
        section_definition = None
        if 'automatic' in request:
            if request['automatic'] is not True:
                raise ValueError('Invalid automatic selection request')
            from .input_bindings import compile_workflow
            section_definition, _ = compile_workflow(self.workflows[request['workflow']],
                                                      supplied['sources'], supplied['bindings'])
        if 'sections' in request:
            from .input_bindings import compile_workflow
            supplied = request['sections']
            if not isinstance(supplied, dict) or set(supplied) != {'sources','bindings'}:
                raise ValueError('Section preview requires explicit input bindings')
            section_definition, _ = compile_workflow(self.workflows[request['workflow']],
                                                     supplied['sources'], supplied['bindings'])
            if {str(Path(v['path']).resolve()).casefold() for v in supplied['sources'].values()} != {p.casefold() for p in paths}:
                raise ValueError('Section sources must match selected files')
        connector = self.connector_factory(request['binding'])
        with self.guard:
            if self.closed:
                raise ValueError('Service is closing')
            if self.active is not None:
                raise BusyError('CAD worker is busy')
            self.active = 'input-catalog'
            try:
                future = self.pool.submit(self._input_catalog, connector, paths, surface, section_definition, preview)
            except Exception:
                self.active = None
                raise
        result = future.result()
        # 仅复用已登记文件的单位与坐标声明，所有几何仍按当前构造树解析与校验。
        if result.get('sources'):
            assets=self.workflows[request['workflow']].get('external_objects',{}).values()
            result['coordinates_verified']=all(
                any(asset.get('sha256')==source['sha256'] and asset.get('unit')=='mm'
                    and asset.get('coordinate_system')=='design_global' for asset in assets)
                for source in result['sources'].values())
        result['roles'] = {name: spec['family'] for name, spec in roles.items()}
        result['guide_roles'] = ['twelve', 'nine', 'six'] if any(
            step['operation'] == 'rim_guides' for step in self.workflows[request['workflow']]['steps']) else []
        result['spoke_boundaries'] = any(step['operation'] == 'reference_spoke_locators'
                                        for step in self.workflows[request['workflow']]['steps'])
        result['section_roles'] = [f'Section{clock}Source{i}' for clock in ('12','6') for i in range(1,6)] if any(
            step['operation']=='section_sources' for step in self.workflows[request['workflow']]['steps']) else []
        return result

    def _input_catalog(self, connector, paths, surface, section_definition=None, preview=None):
        initialized = False
        try:
            if self.worker_context:
                self.worker_context(True)
            else:
                import pythoncom
                pythoncom.CoInitialize()
            initialized = True
            from .input_catalog import inspect, section_curves
            if section_definition is not None and preview is not None:
                from .auto_selection import resolve
                from .input_bindings import snapshot
                app = connector()
                edges = inspect(app, paths, surface, preview)['surface_edges']
                if any(edges[k] != v for k, v in surface.items()):
                    raise ValueError('A 面来源已变化，请重新载入设计输入。')
                operations = {step['operation'] for step in section_definition['steps']}
                frozen = section_definition['input_snapshot']
                curves = None
                if 'section_sources' in operations:
                    sections = section_curves(app, section_definition)
                    if sections['input_snapshot'] != frozen:
                        raise ValueError('截交曲线来源已变化，请重新载入设计输入。')
                    curves = sections['candidates']
                picks = resolve(edges['candidates'], curves, 'reference_spoke_locators' in operations)
                checked = snapshot(**frozen, **picks)
                checked.pop('required_roles')
                return {'resolved_inputs': checked}
            if section_definition is not None:
                return {'section_curves':section_curves(connector(),section_definition)}
            return inspect(connector(), paths, surface, preview)
        finally:
            try:
                if initialized:
                    if self.worker_context:
                        self.worker_context(False)
                    else:
                        import pythoncom
                        pythoncom.CoUninitialize()
            finally:
                with self.guard:
                    self.active = None

    def _workflow_with_inputs(self, name, input_paths):
        """提案和执行共用登记输入校验；换路径不改变文件身份或对象绑定。"""
        if name not in self.workflows:
            raise ValueError('Workflow is not registered')
        definition = copy.deepcopy(self.workflows[name])
        if not isinstance(input_paths, dict) or set(input_paths) - set(definition.get('external_objects', {})):
            raise ValueError('Input paths must refer to registered inputs')
        for identity, value in input_paths.items():
            if not isinstance(value, str) or not value or not Path(value).is_absolute():
                raise ValueError('Selected input must be an absolute CATPart path')
            source = Path(value).resolve(strict=True)
            if not source.is_file() or source.suffix.lower() != '.catpart':
                raise ValueError('Selected input must be a CATPart file')
            if runtime.digest(source) != definition['external_objects'][identity]['sha256']:
                raise ValueError('Selected input differs from registered SHA256; new design inputs require registered object bindings')
            definition['external_objects'][identity]['path'] = str(source)
        return definition

    def _runtime_root(self, task_id):
        """任务记录持有产物位置；所有查询、恢复及展示使用同一位置。"""
        task = runtime.read(self._directory(task_id) / 'task.json')
        return Path(task['runtime_root'])

    def _directory(self, identity):
        if not isinstance(identity, str) or not re.fullmatch(r"[0-9a-f]{32}", identity):
            raise ValueError("Invalid task/request ID")
        return self.root / identity

    def inspect(self, task_id):
        directory = self._directory(task_id)
        task = runtime.read(directory / "task.json")
        states = list(Path(task['runtime_root']).glob("*/state.json"))
        if len(states) > 1:
            raise ValueError("Ambiguous runtime state")
        return {"task_id": task_id, "workflow": task["workflow"], "runtime_root": task['runtime_root'],
                "state": runtime.read(states[0]) if states else None}

    def model_context(self, task_id):
        """模型只接收经文件哈希核验的标量状态；业务原件路径和CAD内容留在服务端。"""
        snapshot = self.inspect(task_id)
        state = snapshot['state']
        if not state:
            return {'task_id': task_id, 'workflow': snapshot['workflow'], 'state': None}
        folder = self._runtime_root(task_id) / state['run_id']
        for record in state['outputs'].values():
            path = (folder / record['file']).resolve()
            if not path.is_relative_to(folder.resolve()) or runtime.digest(path) != record['sha256']:
                raise ValueError('Persisted asset differs from executor state')
        result = {key: state[key] for key in ['run_id', 'revision', 'status', 'parameters', 'attempts',
                    'completed', 'recovery', 'ds_status'] if key in state}
        if 'attempts' in result:
            result['attempts']=flow.effective_attempts(state)
            if 'parameters' in result:
                result['parameters']=flow.effective_candidate(state,result['parameters'])
        if state.get('engineering_report') is not None:
            report = state['engineering_report']
            # 模型获得逐项缺口，不发送测量证据中的本机路径、原始COM异常或CAD内容。
            fields = {'id', 'name', 'status', 'measurement_status', 'reason', 'next_action'}
            rule_fields = {'id','name','source_cells','target_mm','actual_mm','deviation_mm',
                           'numerical_tolerance_mm','status','scope'}
            result['engineering_checks'] = {
                'ds_status': report['ds_status'],
                'rule_counts':report.get('rule_counts',{}),
                'scope_gaps': report.get('scope_gaps', []),
                'results': [{**{key: value for key, value in item.items() if key in fields},
                             'rule_results':[{key:value for key,value in rule.items() if key in rule_fields}
                                             for rule in item.get('rule_results',[])]}
                            for item in report['results']]}
        if state.get('check'):
            check = state['check']
            fields = {'id', 'measurement', 'actual', 'value', 'minimum', 'maximum', 'unit', 'passed', 'version', 'source'}
            result['check'] = {'step': check['step'], 'results': [
                {key: value for key, value in item.items() if key in fields}
                for item in check.get('results', [check])]}
            if state['status'] == 'check_failed':
                failed_step = next((step for step in state['flow']['steps'] if step['id']==check['step']), None)
                if failed_step and failed_step['operation'] in {'section_profile','section_pair_profiles','reference_baffle_profile'}:
                    measured = state['outputs'].get(failed_step['output'], {}).get('measurements', {})
                    diagnosis = checks.profile_diagnosis(failed_step, measured)
                    if diagnosis:
                        result['check']['diagnosis'] = {**diagnosis, 'output':failed_step['output'],
                            'parameter_direction':'unknown; dependency alone does not establish how to correct geometry'}
        result['measurements'] = {name: {key: value for key, value in record['measurements'].items()
                                       if isinstance(value, (int, float))}
                                  for name, record in state['outputs'].items() if record['measurements']}
        produced = {step['output'] for step in state['flow']['steps']}
        result['saved_cad_outputs'] = [name for name, record in state['outputs'].items()
                                      if name in produced and record['file'].lower().endswith('.catpart')]
        budget = flow.attempt_budget(state)
        remaining = budget['remaining'] if budget else 0
        eligible = state['status'] in {'check_failed','waiting_confirmation','completed'} and remaining>0
        failed = state.get('check',{}).get('step') if state['status']=='check_failed' else None
        adjustable = {}
        if eligible:
            for name,spec in state['flow'].get('parameters',{}).items():
                if 'freeze' in spec:
                    continue
                affected = flow.rebuild_plan(state['flow'],{name},[s['id'] for s in state['flow']['steps']])['invalidated']
                if failed and failed not in affected:
                    continue
                adjustable[name] = {**flow.parameter_context(spec),
                                    'current':state['parameters'][name], 'affected_steps':affected}
                adjustable[name].setdefault('business_range_status','not_provided')
        actions = ['read_report','stop']
        if state['status']=='waiting_confirmation': actions.append('confirm_stage')
        if adjustable: actions.append('propose_single_parameter_change')
        result['decision_context'] = {'allowed_actions':actions,'remaining_attempts':remaining,'attempt_budget':budget,
                                      'failed_step':failed or state.get('failed_step'),
                                      'adjustable_parameters':adjustable,
                                      'check_rules_mutable':False,
                                      'scope':'Declared parameter bounds are technical contracts; unknown business ranges remain unknown. Confirmation belongs to the application user.'}
        return {'task_id': task_id, 'workflow': snapshot['workflow'], 'state': result}

    def receipt(self, request_id):
        with self.guard:
            return runtime.read(self._directory(request_id) / "receipt.json")

    def reports(self, task_id):
        return self.review(task_id)['reports']

    def review(self, task_id):
        """一次读取运行状态；报告与可提交的确认版本来自同一快照。"""
        snapshot = self.inspect(task_id)
        state = snapshot["state"]
        if not state:
            return {**snapshot, 'reports': []}
        folder = Path(snapshot['runtime_root']) / state["run_id"]
        records = list(state.get("check_reports", {}).values())
        pending = state.get("pending_confirmation")
        if pending:
            records.append({"file": pending["report"], "sha256": pending["fingerprint"]})
        elif state['status']=='completed' and state.get('completed'):
            final = state.get('confirmations', {}).get(state['completed'][-1])
            if final:
                records.append({"file": final["report"], "sha256": final["fingerprint"]})
        result = []
        for record in records:
            path = (folder / record["file"]).resolve()
            if not path.is_relative_to(folder.resolve()):
                raise ValueError("Report asset changed")
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != record["sha256"]:
                raise ValueError("Report asset changed")
            result.append(json.loads(data))
        if pending:
            step = next(s for s in state['flow']['steps'] if s['id'] == pending['step'])
            if runtime.confirmation_report(state, step) != data:
                raise ValueError('Confirmation report no longer matches this stage')
        if state.get('engineering_report') is not None:
            engineering = state['engineering_report']
            if engineering['run_id'] != state['run_id'] or engineering['revision'] != state['revision']:
                raise ValueError('Engineering report version mismatch')
            result.append(engineering)
        recovery=runtime.execution_recovery_report(folder,state)
        if recovery is not None:result.append(recovery)
        display = self._display_issue(task_id, state)
        if display:
            result.append(display)
        issue = self._export_issue(task_id, state)
        if issue:
            result.append(issue)
        elif state['status'] == 'check_failed':
            from .proposal_service import recovery_target
            definition = self.workflows.get(snapshot['workflow'])
            if definition and recovery_target(definition, state):
                result.append({'kind': 'rule_recovery', 'run_id': state['run_id'],
                               'revision': state['revision']})
        return {**snapshot, 'reports': result}

    def submit(self, request, *, trial_basis=None):
        """相同request_id与相同内容复用回执；未知结果不发起第二次修改。"""
        if runtime.execution_signature() != self.code_signature:
            raise ValueError("Execution code changed; restart service before submitting")
        request = copy.deepcopy(request)
        request_id = request["request_id"]
        directory = self._directory(request_id)
        command = request["command"]
        if command not in {"start", "resume", "confirm", "retry", "retry_inputs", "reconcile", "republish", "present"}:
            raise ValueError("Unsupported command")
        fields = {"request_id", "command"}
        fields |= {"workflow", "binding", "parameters"} if command == "start" else {"task_id", "expected_revision"}
        fields |= {"parameter_changes"} if command == "resume" else set()
        fields |= {"fingerprint", "confirmed_by"} if command == "confirm" else set()
        optional = {'input_paths', 'output_directory', 'primary_input', 'design_inputs'} if command == 'start' else set()
        if set(request) - fields - optional or fields - set(request):
            raise ValueError("Command fields do not match contract")
        if command == "start":
            if request["workflow"] not in self.workflows:
                raise ValueError("Workflow is not registered")
            runtime.validated_values(self.workflows[request["workflow"]], request["parameters"])
            primary = request.get('primary_input')
            if 'design_inputs' in request:
                from .input_bindings import DESIGN_FIELDS, compile_design_request
                supplied = request['design_inputs']
                if (set(request) & {'input_paths', 'primary_input'} or not isinstance(supplied, dict)
                        or not {'sources', 'bindings'} <= set(supplied)
                        or set(supplied) - DESIGN_FIELDS):
                    raise ValueError('Explicit design inputs cannot mix with sample path overrides')
                definition, primary = compile_design_request(self.workflows[request['workflow']], supplied)
            else:
                definition = self._workflow_with_inputs(request['workflow'], request.get('input_paths', {}))
            if definition.get('id')=='real-design-inputs-generated-armature':
                from .steering_wheel.design_parameters import configure_design
                configure_design(self.workflows[request['workflow']], definition, trial_basis or {})
                if trial_basis is not None:
                    definition['design_policy']['engineering_trial'] = True
            runtime_root = directory / 'runtime'
            external = definition.get('external_objects', {})
            if primary is not None and (not isinstance(primary, str) or primary not in external):
                raise ValueError('Primary input must be a registered input')
            if 'output_directory' in request:
                value = request['output_directory']
                if not isinstance(value, str) or not value or not Path(value).is_absolute():
                    raise ValueError('Output directory must be absolute')
                output = Path(value).resolve(strict=True)
                if not output.is_dir():
                    raise ValueError('Output directory must exist')
                runtime_root = output / ('ai-cad-' + request_id)
            elif external:
                if primary is None:
                    if len(external) != 1:raise ValueError('Select a primary input for the output location')
                    primary = next(iter(external))
                source = Path(external[primary]['path'])
                if not source.is_absolute() or not source.is_file():
                    raise ValueError('Select an existing primary input before choosing its adjacent output directory')
                runtime_root = source.resolve().parent / 'AI_CAD_Output' / ('ai-cad-' + request_id)
            self.connector_factory(request["binding"])
            task_id = request_id
        else:
            task_id = request["task_id"]
            self._directory(task_id)
            if type(request["expected_revision"]) is not int:
                raise ValueError("Expected revision must be an integer")
            if command == "resume" and len(request["parameter_changes"]) != 1:
                raise ValueError("Change one design parameter per call")
        with self.guard:
            if self.closed:
                raise ValueError("Service is closing")
            receipt_path = directory / "receipt.json"
            if receipt_path.exists():
                previous = runtime.read(receipt_path)
                if previous["request"] != request:
                    raise ValueError("Request ID reused with different content")
                return previous
            if self.active is not None:
                raise BusyError("CAD worker is busy")
            if command != "start":
                task = runtime.read(self._directory(task_id) / "task.json")
                previous_jobs = [runtime.read(p) for p in self.root.glob("*/receipt.json")]
                if any(j["task_id"] == task_id and j["phase"] == "interrupted_unknown" for j in previous_jobs):
                    raise ValueError("Interrupted task requires reconciliation; automatic retry is disabled")
                state = self.inspect(task_id)["state"]
                if not state:
                    raise ValueError("Missing runtime")
                if state["revision"] != request["expected_revision"]:
                    raise StaleRevision("Stale revision")
                if command == 'republish' and not self._export_issue(task_id, state):
                    raise StaleRevision('No pending report export for this revision')
                display = self._display_issue(task_id, state)
                if command == 'present' and (not display or self._export_issue(task_id, state)):
                    raise StaleRevision('No pending presentation for this revision or report export required')
                if display and command not in {'republish', 'present'}:
                    raise StaleRevision('Stage must be presented before continuing')
                if command == "resume":
                    runtime.plan_resume(state, request["parameter_changes"])
            directory.mkdir(exist_ok=False)
            if command == "start":
                # 每个任务独立新建产物根，禁止覆盖用户已有目录。
                try:
                    runtime_root.mkdir(parents=True, exist_ok=False)
                except OSError:
                    directory.rmdir()  # 仅移除刚建立的空任务目录，保留所有既有产物。
                    raise
                task = {"workflow": request["workflow"], "binding": request["binding"],
                        "definition": definition, 'runtime_root': str(runtime_root), 'primary_input': primary}
                save(directory / "task.json", task)
            receipt = {"request_id": request_id, "task_id": task_id, "phase": "accepted", "request": request}
            save(receipt_path, receipt)
            self.active = request_id
            self.pool.submit(self._execute, request, task_id, task)
            return receipt

    def _execute(self, request, task_id, task):
        receipt_path = self._directory(request["request_id"]) / "receipt.json"
        receipt = runtime.read(receipt_path)
        initialized = False
        try:
            if runtime.execution_signature() != self.code_signature:
                raise ValueError("Execution code changed before worker started")
            if request['command'] == 'republish':
                snapshot = self.inspect(task_id)
                folder = Path(snapshot['runtime_root']) / snapshot['state']['run_id']
                with runtime.lock(folder):
                    state = self.review(task_id)['state']
                    if state['revision'] != request['expected_revision']:
                        raise StaleRevision('Stale report revision')
                    runtime.verify_versions(state)
                    _publish_reports(folder, state, receipt)
                receipt['phase'] = 'returned'
                return
            if self.worker_context:
                self.worker_context(True)
            else:
                import pythoncom
                pythoncom.CoInitialize()
            initialized = True
            receipt["phase"] = "running"
            with self.guard:
                save(receipt_path, receipt)
            connector = self.connector_factory(task["binding"])
            with cad_session.session(connector):
                if request['command'] == 'present':
                    state = self.inspect(task_id)['state']
                    folder = self._runtime_root(task_id) / state['run_id']
                    with runtime.lock(folder):
                        state = self.review(task_id)['state']
                        if state['revision'] != request['expected_revision']:
                            raise StaleRevision('Stale presentation revision')
                        runtime.verify_versions(state)
                        previous = self._display_issue(task_id, state)
                        if not previous:
                            raise StaleRevision('No matching presentation failure')
                        _present_stage(folder, state, receipt, previous=previous)
                    receipt['phase'] = 'returned'
                    return
                connector()  # 在任何运行产物或CAD修改前验证宿主。
                command = request["command"]
                options = {}
                proposal_path = self.proposals.root / (request['request_id'] + '.json')
                if command in ('start','resume') and proposal_path.is_file():
                    proposal = runtime.read(proposal_path)
                    if proposal.get('execution_request') == request:
                        options['instruction'] = {
                            'text': proposal['request']['requirement'],
                            'feedback': [r['feedback'] for r in proposal.get('review_history', [])],
                            'reason': proposal['proposal']['reason'],
                            'changes': proposal['proposal']['parameters']}
                if command == "start":
                    runtime.start(task["definition"], request["parameters"], self._runtime_root(task_id), **options)
                else:
                    state = self.inspect(task_id)["state"]
                    folder = self._runtime_root(task_id) / state["run_id"]
                    revision = request["expected_revision"]
                    if command == "resume":
                        runtime.resume(folder, revision, request["parameter_changes"], **options)
                    elif command == "confirm":
                        runtime.confirm(folder, revision, request["fingerprint"], request["confirmed_by"])
                    else:
                        getattr(runtime, command)(folder, revision)
                state = self.inspect(task_id)["state"]
                if state:
                    _publish_reports(self._runtime_root(task_id) / state['run_id'], state, receipt)
                    _present_stage(self._runtime_root(task_id) / state['run_id'], state, receipt)
            receipt["phase"] = "returned"
        except Exception as error:
            receipt.update(phase="rejected_or_failed", error=str(error))
        finally:
            try:
                if initialized:
                    if self.worker_context:
                        self.worker_context(False)
                    else:
                        import pythoncom
                        pythoncom.CoUninitialize()
            except Exception as error:
                receipt.update(phase="rejected_or_failed", error="Worker cleanup: " + str(error))
            with self.guard:
                save(receipt_path, receipt)
                self._index_receipt(receipt)
                self.active = None

    def request_shutdown(self):
        """关闭接单入口必须同时核对两个worker；不取消已有CAD或模型请求。"""
        # 审阅接受路径也先持有提案锁再进入任务锁，保持相同顺序。
        with self.proposals.lock:
            with self.guard:
                if self.active is not None or self.proposals.active is not None:
                    raise BusyError('CAD或模型请求仍在执行，请完成后再退出或重新配置')
                self.closed = True
                self.proposals.closed = True
        return {'status': 'stopping'}

    def close(self):
        with self.guard:
            self.closed = True
        self.proposals.close()
        self.pool.shutdown(wait=True)
