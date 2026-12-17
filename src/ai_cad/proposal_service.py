"""应用层提案与审阅记录：模型异步提参，接受后复用既有任务入口。"""
import copy
import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from ai_cad.publication import replace_metadata
from . import model_adapter, input_bindings
from .application import StaleRevision
from .parameter_intent import trial_basis
from .steering_wheel import runtime, flow


# 对显式结构要求做本地拦截。其他措辞由 Skill 结合流程范围判读。
_STRUCTURE_TERMS = {
    'alternative_layout': r'(?:单|三|四|多|1|3|4)辐(?:条|式|方向盘)|(?:三|四|3|4)(?:条|根)辐条',
    'six_oclock_spoke': r'(?:6|六)点(?:钟)?(?:位置|处|方向|的|下方|钟方向|新增|增加|添加|加入|一根|一条)*辐条|下辐条',
    'independent_sides': r'(?:禁止|不得|不允许|不能|不要|不再|不|取消)(?:用|使用|采用|进行)?(?:左右|整体|整轮|骨架|轮圈|辐条|辐板)?镜像|(?:非对称|不对称)(?:式|的)?(?:骨架|平台|方向盘|辐条|辐板)|左右(?:两侧)?(?:辐条|辐板|骨架)(?:独立|非对称|不对称|不同)',
    'hub_interface': r'(?<![a-z])hub(?![a-z])|轮毂安装接口',
    'clock_spring_mount': r'时钟弹簧(?:的)?(?:安装|固定|定位)?孔',
    'cover_mount': r'底罩(?:的)?(?:安装|固定)(?:柱|孔|结构|点)',
}


def structure_conflicts(definition, requirement, reviews):
    """保留未解决的结构要求，普通改参意见不能隐式撤销之前的要求。"""
    from unicodedata import normalize
    gaps = {gap['feature']: gap for gap in definition.get('scope_gaps', [])
            if gap.get('feature') in _STRUCTURE_TERMS and gap['status']=='not_implemented'}
    unresolved = {}
    for text in [requirement, *(item['feedback'] for item in reviews)]:
        text = re.sub(r'\s+', '', normalize('NFKC', text).lower())
        for clause in re.split('[，,。；;！!？?]', text):
            if clause in {'改用样件结构', '沿用样件结构'}:
                unresolved.clear()
                continue
            for key, gap in gaps.items():
                for match in re.finditer(_STRUCTURE_TERMS[key], clause):
                    prefix = clause[:match.start()]
                    if not re.search(r'(?:不要|不能|不再|不)(?:取消|撤销|移除|去掉)$', prefix) and re.search(r'(?:取消|撤销|移除|去掉|无需|不需要|不要求|不再|不要|不)(?:生成|创建|增加|添加|安装|构建|采用|使用|设计|做|含|保留)?$', prefix):
                        unresolved.pop(key, None)
                    else:
                        unresolved[key] = gap
    return list(unresolved.values())


def recovery_target(definition, state):
    """仅支持样件 V45 固定值复位。未知范围、其他失败或预算耗尽均停下。"""
    from .steering_wheel import checks
    if state.get('status') != 'check_failed' or len(state['attempts']) >= definition['max_attempts']:
        return None
    check = state.get('check', {})
    failed = [r for r in check.get('results', []) if r.get('passed') is False]
    if len(failed)!=1 or failed[0]['id']!='Q06.baffle_thickness':
        return None
    step = next((s for s in definition['steps'] if s['id']==check.get('step')), None)
    if not step or step['operation']!='reference_baffle_solid' or step.get('engineering_rules')!=['Q06.baffle_thickness']:
        return None
    binding = step['parameters'].get('thickness_mm')
    name = binding.get('parameter') if isinstance(binding,dict) else None
    if name != 'baffle_thickness_mm':
        return None
    if 'freeze' in definition['parameters'][name]:
        return None
    target = definition['parameters'][name]['default']
    rule = next(r for r in checks.rules_for(step) if r['id']==failed[0]['id'])
    if (not rule['minimum'] <= target <= rule['maximum']
            or any(failed[0].get(k)!=rule[k] for k in ('version','unit','measurement','minimum','maximum'))
            or {**state['parameters'],name:target} in state['attempts']):
        return None
    return {name:target}


def relative_target(definition, state, record):
    """模型识别方向，按当前实测和唯一适用的样件判据求目标。"""
    import math
    text = (record['review_history'][-1]['feedback'] if record['review_history']
            else record['request']['requirement'])
    key = 'baffle_thickness_mm'
    if ('辐板' not in text or re.search(r'\d|毫米|公分|mm|成|不|别|保持|禁止|勿|取消|同时|以及|轮圈|辐条|角度|宽度|或者|[?？]', text, re.I)):
        return None
    target = recovery_target(definition,state)
    if not target:
        return None
    actual = next(r for r in state['check']['results'] if r.get('passed') is False).get('actual')
    current = state['parameters'].get(key)
    if not all(type(x) in (int,float) and math.isfinite(x) for x in (actual,current)):
        return None
    if not math.isclose(actual,current,abs_tol=1e-6,rel_tol=0):
        return None
    sign = {'thin_baffle':-1, 'thicken_baffle':1}[record['direction']]
    return target if (target[key]-actual)*sign > 1e-6 else None


def _trial_basis(record, definition):
    if record['purpose'] in ('rule_recovery','relative_edit'):
        return {}  # 此路径另行重算唯一的固定判据及当前版本。
    history = record['review_history']
    instruction = history[-1]['feedback'] if history else record['request']['requirement']
    basis = trial_basis(definition, record['proposal'], instruction, initial='task_id' not in record['request'])
    if definition.get('id')=='real-design-inputs-generated-armature':
        from .parameter_intent import design_objectives
        # 规格由用户的完整独立指令选择，模型给出的同值不构成依据。
        if 'task_id' not in record['request']:
            clauses = [re.sub(r'\s+', '', c) for c in re.split(r'[,，。；;\n]', instruction)]
            cover = [c for c in clauses if '底罩发泡厚度' in c]
            if cover:
                match = re.fullmatch(r'底罩发泡厚度为([0-9]+(?:\.[0-9]+)?)(?:毫米|mm)', cover[0])
                if len(cover)!=1 or not match or not 0 < float(match[1]) < float('inf'):
                    raise flow.ParameterPolicyError('请单独指定一次底罩发泡厚度为正数毫米')
                basis['cover_foam_mm'] = float(match[1])
            if '采用V1.1第14页12点截面规格' in clauses:
                if any('截面规格' in c and c!='采用V1.1第14页12点截面规格' for c in clauses):
                    raise flow.ParameterPolicyError('12 点截面规格指令不唯一')
                if record['proposal']['parameters'].get('section12_width_mm',13.) != 13.:
                    raise flow.ParameterPolicyError('V1.1 图 1-c 的 12 点截宽为 13 mm', constraint='fixed_section12_width', target_mm=13)
                basis['section12_spec'] = 'V1.1-F14-1c'
        wheel_limits={}
        wheel_goal=None
        limits = {}
        preference = None
        for text in [record['request']['requirement'], *(item['feedback'] for item in history)]:
            current, priority, whole, goal = design_objectives(text)
            wheel_limits.update(whole)
            wheel_goal=goal or wheel_goal
            limits.update(current)
            preference = priority or preference
        if wheel_limits and not wheel_goal:
            raise flow.ParameterPolicyError('请同时指定“整轮骨架尽可能填满”，以启用整轮候选比较。')
        if wheel_goal:
            if preference:
                raise flow.ParameterPolicyError('整轮和中间段仅选择一个优化目标。', constraint='single_optimization_region')
            basis['wheel_limits_mm']=wheel_limits
        if preference:
            basis['middle_priority'] = preference
        if limits or preference or wheel_goal:
            if 'task_id' in record['request'] or ('input_snapshot' not in record and not record['request'].get('input_paths')):
                raise flow.ParameterPolicyError('间距与填充目标需在选择设计输入后新建任务指定。', constraint='new_design_required')
            basis['middle_limits_mm'] = limits
    return basis


class ProposalService:
    """只拥有提案生命周期；CAD状态与执行仍归Application及执行器。"""

    def __init__(self, application, proposer=None):
        self.application = application
        self.proposer = proposer
        self.root = application.root / 'proposals'
        self.root.mkdir(exist_ok=True)
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='ai-cad-model')
        self.active = None
        self.closed = False
        for path in self.root.glob('*.json'):
            record = runtime.read(path)
            if record['status'] in {'generating', 'accepting'}:
                record['status'] = 'interrupted_unknown'
                self._save(record)  # 不重放模型请求或CAD提交。

    def _path(self, identity):
        if not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{32}', identity):
            raise ValueError('Invalid proposal ID')
        return self.root / (identity + '.json')

    def _save(self, record):
        path = self._path(record['id'])
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
        replace_metadata(temporary, path)

    def inspect(self, identity):
        with self.lock:
            return runtime.read(self._path(identity))

    def create(self, request):
        request = copy.deepcopy(request)
        required = {'proposal_id', 'workflow', 'requirement', 'binding'}
        optional = {'task_id', 'expected_revision', 'input_paths', 'output_directory', 'primary_input', 'previous_proposal', 'design_inputs', 'rule_recovery'}
        if not isinstance(request, dict) or required - set(request) or set(request) - required - optional:
            raise ValueError('Invalid proposal request fields')
        if not isinstance(request['requirement'], str) or not request['requirement'].strip():
            raise ValueError('Design requirement is required')
        if ('task_id' in request) != ('expected_revision' in request):
            raise ValueError('Recovery proposal requires task ID and revision')
        if 'rule_recovery' in request and (request['rule_recovery'] is not True or 'task_id' not in request):
            raise ValueError('Rule recovery requires an existing task')
        path = self._path(request['proposal_id'])
        with self.lock:
            if path.exists():
                record = runtime.read(path)
                if record['request'] != request: raise ValueError('Proposal ID reused with different request')
                return record
            if self.closed or self.active is not None: raise ValueError('Proposal worker unavailable or busy')
            if self.proposer is None: raise ValueError('Model service is not configured')
            workflow = self.application.capabilities()[request['workflow']]
            state = None
            input_snapshot = None
            if 'task_id' in request:
                task = runtime.read(self.application._directory(request['task_id']) / 'task.json')
                if task['binding'] != request['binding'] or task['workflow'] != request['workflow']:
                    raise ValueError('Proposal belongs to another task binding/workflow')
                if set(request) & {'input_paths', 'output_directory', 'primary_input', 'design_inputs'}:
                    raise ValueError('Recovery cannot change task inputs or output location')
                state = self.application.model_context(request['task_id'])['state']
                if not state or state['revision'] != request['expected_revision'] or state['status'] not in {'check_failed','waiting_confirmation','completed'}:
                    raise ValueError('Task proposal requires current failed check or stage review/completion')
                state['proposal_purpose'] = 'check_recovery' if state['status']=='check_failed' else 'user_change'
            elif 'design_inputs' in request:
                supplied = request['design_inputs']
                if (set(request) & {'input_paths', 'primary_input'} or not isinstance(supplied, dict)
                        or not {'sources', 'bindings'} <= set(supplied)
                        or set(supplied) - input_bindings.DESIGN_FIELDS):
                    raise ValueError('Explicit design inputs cannot mix with sample path overrides')
                prepared, _ = input_bindings.compile_design_request(self.application.workflows[request['workflow']], supplied)
                input_snapshot = prepared['input_snapshot']
            else:
                self.application._workflow_with_inputs(request['workflow'], request.get('input_paths', {}))
            previous = None
            if request.get('previous_proposal'):
                previous = self.inspect(request['previous_proposal'])
                old = {k: v for k, v in previous['request'].items() if k not in {'proposal_id', 'previous_proposal'}}
                current = {k: v for k, v in request.items() if k not in {'proposal_id', 'previous_proposal'}}
                if previous['status'] != 'rejected' or old != current:
                    raise ValueError('Reproposal must retain rejected proposal context')
            definition = self.application.workflows[request['workflow']]
            record = {'id': request['proposal_id'], 'request': copy.deepcopy(request), 'status': 'generating',
                      'code_signature': self.application.code_signature,
                      'workflow_signature': hashlib.sha256(json.dumps(definition, sort_keys=True).encode()).hexdigest(),
                      'state_revision': state['revision'] if state else None,
                      'purpose': state['proposal_purpose'] if state else 'initial_design',
                      'review_history': copy.deepcopy(previous['review_history']) if previous else []}
            if request.get('rule_recovery'):
                if state['status']!='check_failed':
                    raise ValueError('Rule recovery requires a failed check')
                record['purpose'] = state['proposal_purpose'] = 'rule_recovery'
                record['authorized_change'] = recovery_target(definition, state)
                if not record['authorized_change']:
                    record['reason_code'] = 'no_authorized_recovery'
                    record.update(status='ready', proposal={'decision':'stop','parameters':{},
                        'reason':'缺少唯一的固定恢复依据，或可用候选已耗尽。请提供具体修改意见。'})
                    self._save(record)
                    return record
            if input_snapshot is not None:
                record['input_snapshot'] = input_snapshot
            if previous:
                record['review_history'].append({'proposal': previous['proposal'], 'feedback': previous['feedback']})
            conflicts = structure_conflicts(definition, request['requirement'], record['review_history'])
            if conflicts:
                reason = '当前流程缺少以下结构。' + '。'.join(
                    gap['subject'] + '，' + gap['next_action'] for gap in conflicts)
                record.update(status='ready', reason_code='unsupported_structure', unsupported_features=[gap['feature'] for gap in conflicts],
                              proposal={'decision':'stop', 'parameters':{},
                                        'reason':reason+'。如同意放弃这些结构要求，请回复“改用样件结构”。'})
                self._save(record)
                return record
            self._save(record)
            if state and record['purpose'] in ('check_recovery','user_change') and 'baffle_thickness_mm' in definition['parameters']:
                state['relative_edit'] = True
            self.active = record['id']
            self.pool.submit(self._generate, record, workflow, state)
            return copy.deepcopy(record)

    def _generate(self, record, workflow, state):
        try:
            if 'input_snapshot' in record:
                input_bindings.verify(record['input_snapshot'])
            from .parameter_intent import whole_fill_request
            source = record['request']
            instructions = [source['requirement'], *(item['feedback'] for item in record['review_history'])]
            if (state is None and self.application.workflows[source['workflow']].get('id') == 'real-design-inputs-generated-armature'
                    and ('input_snapshot' in record or source.get('input_paths'))
                    and all(whole_fill_request(text) for text in instructions)):
                proposal = dict(decision='propose', parameters={},
                                reason='将在保持轮圈和辐板的条件下试调辐条，比较组合后的骨架体积。临时间距依据和实测结果见报告。')
            else:
                proposal = self.proposer(requirement=source['requirement'], workflow=workflow,
                                         state=state, reviews=record['review_history'])
            record['proposal'] = model_adapter.validate_proposal(proposal, workflow, state)
            if proposal['decision'] in ('thin_baffle','thicken_baffle'):
                definition = self.application.workflows[record['request']['workflow']]
                record.update(purpose='relative_edit',direction=proposal['decision'])
                from .interaction import thickness
                record['thickness'] = thickness(state)
                target = relative_target(definition,state,record)
                record['reason_code'] = 'sample_recovery' if target else 'no_authorized_adjustment'
                if not target and record['thickness'].get('source_cells') == 'V45' and record['thickness'].get('status') == 'passed':
                    record['reason_code'] = 'sample_target_reached'
                if target:
                    old = state['parameters']['baffle_thickness_mm']
                    new = target['baffle_thickness_mm']
                    verb = '减薄' if record['direction']=='thin_baffle' else '加厚'
                    record['proposal'] = model_adapter.validate_proposal(dict(decision='propose',parameters=target,
                        reason=f'识别到辐板{verb}要求。本次实测 {old:g} mm，按 Q06 样件 V45 目标调整至 {new:g} mm。'),workflow,state)
                else:
                    record['proposal'] = dict(decision='stop',parameters={},
                        reason='已识别辐板厚度调整意图。当前无法自动调整厚度，请确认适用规格或给出本次试验厚度。')
            if (record['purpose']=='rule_recovery' and proposal['decision']=='propose'
                    and proposal['parameters']!=record['authorized_change']):
                record['reason_code'] = 'rule_conflict'
                record['proposal']={'decision':'stop','parameters':{},
                                    'reason':'模型建议与固定判据不一致，已停止。'}
            if record['proposal']['decision']=='propose':
                definition = self.application.workflows[record['request']['workflow']]
                try:
                    runtime.validated_values(definition, record['proposal']['parameters'],
                                             state['parameters'] if state else None)
                except ValueError as error:
                    record['reason_code'] = 'parameter_precheck_failed'
                    record['proposal']={'decision':'stop','parameters':{},
                                        'reason':'参数预检未通过，请修改意见。'+str(error)}
                else:
                    record['trial_basis'] = _trial_basis(record, definition)
            record['status'] = 'ready'
        except flow.ParameterPolicyError as error:
            record['policy'] = error.policy
            record.update(status='ready', reason_code='parameter_policy', proposal={'decision':'stop','parameters':{},'reason':str(error)})
        except Exception as error:
            record.update(status='failed', error=type(error).__name__)  # 不保存网络异常中的潜在凭据。
        finally:
            with self.lock:
                self._save(record)
                self.active = None

    def review(self, request):
        if set(request) != {'proposal_id', 'decision', 'feedback'} or request['decision'] not in {'accept', 'reject'}:
            raise ValueError('Invalid review fields')
        if not isinstance(request['feedback'], str): raise ValueError('Feedback must be text')
        with self.lock:
            if self.closed: raise ValueError('Proposal service is closing')
            record = self.inspect(request['proposal_id'])
            if record['status'] in {'accepted', 'rejected'}:
                if record['review'] != request: raise ValueError('Proposal already reviewed')
                return record
            if record['status'] != 'ready': raise ValueError('Proposal is not ready for review')
            if request['decision'] == 'reject':
                if not request['feedback'].strip(): raise ValueError('Rejection requires feedback')
                record.update(status='rejected', feedback=request['feedback'], review=copy.deepcopy(request))
                self._save(record)
                return record
            source = record['request']
            definition = self.application.workflows[source['workflow']]
            signature = hashlib.sha256(json.dumps(definition, sort_keys=True).encode()).hexdigest()
            if record['code_signature'] != runtime.execution_signature() or record['workflow_signature'] != signature:
                raise ValueError('Code or workflow changed after proposal')
            if record['proposal']['decision'] != 'propose': raise ValueError('Stop proposal cannot execute')
            if _trial_basis(record, definition) != record.get('trial_basis', {}):
                raise ValueError('Trial authorization changed after proposal')
            if record['purpose'] in ('rule_recovery','relative_edit'):
                context = self.application.model_context(source['task_id'])['state']
                if context['revision']!=record['state_revision']:
                    record.update(status='stale_revision', review=copy.deepcopy(request))
                    self._save(record)
                    raise StaleRevision('Stale revision')
                if record['purpose']=='relative_edit' and record['proposal']['parameters'] != relative_target(definition,context,record):
                    raise ValueError('当前实测或修改方向已变化，请重新提案')
                if record['proposal']['parameters']!=recovery_target(definition, context):
                    raise ValueError('Stale or unsupported rule recovery')
            if 'input_snapshot' in record:
                input_bindings.verify(record['input_snapshot'])
            command = {'request_id': record['id'], 'command': 'resume' if 'task_id' in source else 'start'}
            if 'task_id' in source:
                command.update(task_id=source['task_id'], expected_revision=record['state_revision'],
                               parameter_changes=record['proposal']['parameters'])
            else:
                command.update(workflow=source['workflow'], binding=source['binding'], parameters=record['proposal']['parameters'])
                command.update({k: source[k] for k in ('input_paths', 'output_directory', 'primary_input') if k in source})
                if 'input_snapshot' in record:
                    command['design_inputs'] = {k: copy.deepcopy(record['input_snapshot'][k]) for k in ('sources', 'bindings')}
                    for key in input_bindings.SELECTION_FIELDS:
                        if key in record['input_snapshot']:
                            command['design_inputs'][key] = copy.deepcopy(record['input_snapshot'][key])
            record.update(status='accepting', review=copy.deepcopy(request), execution_request=command)
            self._save(record)  # 先保存确定的请求ID，故障后只能核对该ID，不盲目再建模。
            try:
                if ('design_inputs' in command or (command['command']=='start'
                        and definition.get('id')=='real-design-inputs-generated-armature')):
                    receipt = self.application.submit(command, trial_basis=record.get('trial_basis', {}))
                else:
                    receipt = self.application.submit(command)
            except StaleRevision:
                record.update(status='stale_revision')
                self._save(record)
                raise
            except Exception as error:
                record.update(status='execution_submission_unknown', error=type(error).__name__)
                self._save(record)
                raise
            record.update(status='accepted', receipt=receipt)
            self._save(record)
            return record

    def close(self):
        with self.lock: self.closed = True
        self.pool.shutdown(wait=True)
