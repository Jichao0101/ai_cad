"""开发模型客户端：模型只提参，所有任务和确认经本机服务；不作为独立Agent交付。"""
import argparse
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

if __package__:
    from .cli import call
else:
    from cli import call
from ai_cad import model_adapter
from ai_cad.parameter_intent import trial_basis, ParameterPolicyError


def _save(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def _wait_receipt(connection, request_id, timeout, poll_interval):
    deadline = time.monotonic() + timeout
    while True:
        receipt = call(connection, 'GET', '/receipts/' + request_id)
        if receipt['phase'] not in {'accepted', 'running'}:
            return receipt
        if time.monotonic() >= deadline:
            raise TimeoutError('Observation deadline reached; request remains recorded, do not start another task')
        time.sleep(poll_interval)


def run_session(connection, workflow_name, binding, requirement, skill, session_file, propose,
                *, auto_confirm_technical=False, timeout=600, poll_interval=.5):
    """客户端只保存请求回执日志；任务revision和CAD检查点以服务查询为准。"""
    workflow = call(connection, 'GET', '/capabilities')[workflow_name]
    signature = hashlib.sha256(json.dumps(workflow, sort_keys=True).encode()).hexdigest()
    skill_hash = hashlib.sha256(skill.encode('utf-8')).hexdigest()
    path = Path(session_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        journal = json.loads(path.read_text(encoding='utf-8'))
        if (journal['workflow'] != workflow_name or journal['binding'] != binding
                or journal['workflow_signature'] != signature or journal['skill_sha256'] != skill_hash):
            raise ValueError('Client session workflow, binding or Skill changed')
    else:
        journal = {'workflow': workflow_name, 'workflow_signature': signature, 'skill_sha256': skill_hash,
                   'binding': binding, 'task_id': None, 'pending_request': None, 'decisions': [], 'commands': []}
    journal['requirement'] = requirement
    _save(path, journal)
    while True:
        pending = journal['pending_request']
        if pending:
            # 恢复时只查询原request_id；未知结果或404不得创建第二个建模请求。
            receipt = _wait_receipt(connection, pending['request_id'], timeout, poll_interval)
            journal['commands'].append({'request': pending, 'receipt': receipt})
            if receipt['phase'] != 'returned':
                journal['last_result'] = {'task_id': journal['task_id'], 'command_phase': receipt['phase'],
                                          'error': receipt.get('error'), 'status': 'command_not_completed'}
                _save(path, journal)
                return journal['last_result']
            journal['pending_request'] = None
            _save(path, journal)
        task_id = journal['task_id']
        context = call(connection, 'GET', '/model-context/' + task_id) if task_id else None
        state = context['state'] if context else None
        if task_id and state is None:
            return {'task_id': task_id, 'status': 'runtime_not_created'}
        request = None
        if state and state['status'] == 'waiting_confirmation' and auto_confirm_technical:
            # 确认由宿主授权策略决定，绝不接收模型生成的confirmed_by或指纹。
            snapshot = call(connection, 'GET', '/tasks/' + task_id)['state']
            if snapshot['revision'] != state['revision'] or snapshot['status'] != 'waiting_confirmation':
                raise ValueError('Task changed before technical confirmation')
            if snapshot['pending_confirmation'].get('width_change'):
                return {'task_id':task_id,'status':'waiting_confirmation','reason':'辐板改宽需要单独确认'}
            request = {'request_id': uuid.uuid4().hex, 'command': 'confirm', 'task_id': task_id,
                       'expected_revision': state['revision'],
                       'fingerprint': snapshot['pending_confirmation']['fingerprint'],
                       'confirmed_by': 'user-authorized-automatic-technical-confirmation'}
        elif state and state['status'] != 'check_failed':
            if state['status'] in {'execution_error', 'needs_input', 'waiting_confirmation'}:
                snapshot = call(connection, 'GET', '/tasks/' + task_id)['state']
                context['host_details'] = {key: snapshot[key] for key in
                    ['error', 'failed_step', 'input_issues', 'pending_confirmation'] if key in snapshot}
            journal['last_result'] = context
            _save(path, journal)
            return context
        else:
            if len(journal['decisions']) >= workflow['max_attempts']:
                return {'task_id': task_id, 'status': 'model_decision_budget_exhausted'}
            proposal = model_adapter.validate_proposal(propose(workflow, state), workflow, state)
            try:
                trial_basis(workflow, proposal, requirement, initial=state is None)
            except ParameterPolicyError as error:
                proposal = {'decision':'stop','parameters':{},'reason':str(error)}
            journal['decisions'].append({'revision': state['revision'] if state else None, 'proposal': proposal})
            _save(path, journal)
            if proposal['decision'] == 'stop':
                return {'task_id': task_id, 'status': 'model_stopped', 'reason': proposal['reason']}
            request = {'request_id': uuid.uuid4().hex, 'command': 'resume' if state else 'start'}
            if state:
                request.update(task_id=task_id, expected_revision=state['revision'],
                               parameter_changes=proposal['parameters'])
            else:
                request.update(workflow=workflow_name, binding=binding, parameters=proposal['parameters'])
                journal['task_id'] = request['request_id']
        journal['pending_request'] = request
        _save(path, journal)  # 发送前持久化ID；断线之后能查询，不能盲目重放。
        call(connection, 'POST', '/commands', request)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('requirement')
    parser.add_argument('--connection', type=Path, required=True)
    parser.add_argument('--workflow', required=True)
    parser.add_argument('--binding', type=Path, required=True)
    parser.add_argument('--session', type=Path, required=True, help='Client request journal, e.g. runs/model/session.json')
    parser.add_argument('--skill', type=Path, required=not getattr(sys, 'frozen', False), help='Explicit Skill file; independent of source tree')
    parser.add_argument('--env-file', type=Path, help='Optional local model configuration; process environment takes precedence')
    parser.add_argument('--allow-cloud', action='store_true')
    parser.add_argument('--auto-confirm-technical', action='store_true', help='Requires user authorization; never claims visual review or DS acceptance')
    parser.add_argument('--wait-seconds', type=float, default=600)
    args = parser.parse_args()
    if args.wait_seconds <= 0:
        parser.error('--wait-seconds must be positive')
    env = args.env_file
    if env is not None:
        for line in env.read_text(encoding='utf-8-sig').splitlines():
            if line.strip() and not line.lstrip().startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                os.environ.setdefault(key.strip(), value.strip().strip(chr(34)).strip(chr(39)))
    endpoint = os.environ.get('AI_CAD_MODEL_BASE_URL', os.environ.get('QWEN_BASE_URL', ''))
    model = os.environ.get('AI_CAD_MODEL_NAME', os.environ.get('QWEN_MODEL', ''))
    api_key = os.environ.get('AI_CAD_MODEL_API_KEY', os.environ.get('QWEN_API_KEY', ''))
    from ai_cad.resources import SKILL_ID, skill_text
    skill = skill_text(args.skill or SKILL_ID, Path.cwd())
    connection = json.loads(args.connection.read_text(encoding='utf-8-sig'))
    binding = json.loads(args.binding.read_text(encoding='utf-8-sig'))
    def propose(workflow, state):
        return model_adapter.propose(endpoint=endpoint, model=model, api_key=api_key, skill=skill,
            requirement=args.requirement, workflow=workflow, state=state, allow_cloud=args.allow_cloud)
    result = run_session(connection, args.workflow, binding, args.requirement, skill, args.session, propose,
                         auto_confirm_technical=args.auto_confirm_technical, timeout=args.wait_seconds)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get('state', {}).get('status') == 'completed' else 2


if __name__ == '__main__':
    raise SystemExit(main())
