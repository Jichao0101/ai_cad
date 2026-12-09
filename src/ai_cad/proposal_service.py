"""应用层提案与审阅记录：模型异步提参，接受后复用既有任务入口。"""
import copy
import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from . import model_adapter, input_bindings
from .steering_wheel import runtime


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
        temporary.replace(path)

    def inspect(self, identity):
        with self.lock:
            return runtime.read(self._path(identity))

    def create(self, request):
        request = copy.deepcopy(request)
        required = {'proposal_id', 'workflow', 'requirement', 'binding'}
        optional = {'task_id', 'expected_revision', 'input_paths', 'output_directory', 'primary_input', 'previous_proposal', 'design_inputs'}
        if not isinstance(request, dict) or required - set(request) or set(request) - required - optional:
            raise ValueError('Invalid proposal request fields')
        if not isinstance(request['requirement'], str) or not request['requirement'].strip():
            raise ValueError('Design requirement is required')
        if ('task_id' in request) != ('expected_revision' in request):
            raise ValueError('Recovery proposal requires task ID and revision')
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
                        or set(supplied) - {'sources', 'bindings', 'guide_selections', 'section_selections', 'spoke_selections'}):
                    raise ValueError('Explicit design inputs cannot mix with sample path overrides')
                prepared, _ = input_bindings.compile_workflow(self.application.workflows[request['workflow']],
                                                              supplied['sources'], supplied['bindings'], supplied.get('guide_selections'),
                                                              supplied.get('section_selections'), supplied.get('spoke_selections'))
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
            if input_snapshot is not None:
                record['input_snapshot'] = input_snapshot
            if previous:
                record['review_history'].append({'proposal': previous['proposal'], 'feedback': previous['feedback']})
            self._save(record)
            self.active = record['id']
            self.pool.submit(self._generate, record, workflow, state)
            return copy.deepcopy(record)

    def _generate(self, record, workflow, state):
        try:
            if 'input_snapshot' in record:
                input_bindings.verify(record['input_snapshot'])
            proposal = self.proposer(requirement=record['request']['requirement'], workflow=workflow,
                                     state=state, reviews=record['review_history'])
            record['proposal'] = model_adapter.validate_proposal(proposal, workflow, state)
            record['status'] = 'ready'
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
            signature = hashlib.sha256(json.dumps(self.application.workflows[source['workflow']], sort_keys=True).encode()).hexdigest()
            if record['code_signature'] != runtime.execution_signature() or record['workflow_signature'] != signature:
                raise ValueError('Code or workflow changed after proposal')
            if record['proposal']['decision'] != 'propose': raise ValueError('Stop proposal cannot execute')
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
                    for key in ('guide_selections','section_selections','spoke_selections'):
                        if key in record['input_snapshot']:
                            command['design_inputs'][key] = copy.deepcopy(record['input_snapshot'][key])
            record.update(status='accepting', review=copy.deepcopy(request), execution_request=command)
            self._save(record)  # 先保存确定的请求ID，故障后只能核对该ID，不盲目再建模。
            try:
                receipt = self.application.submit(command)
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
