"""OpenAI兼容模型适配：只提出结构化设计参数，不持有CAD或运行状态。"""
import json
import urllib.request
from urllib.parse import urlparse

from .steering_wheel import flow


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Model redirects are disabled')


def workflow_context(workflow):
    """只发送参数合同和依赖；外部文件、绑定、凭据和完整几何不进入模型请求。"""
    return {
        'fixture_only': workflow['fixture_only'],
        'scope_gaps': workflow.get('scope_gaps', []),
        'parameters': {name: {**flow.parameter_context(spec), **({'default':spec['default']} if 'default' in spec else {})}
                       for name, spec in workflow['parameters'].items()},
        'parameter_effects': workflow['parameter_effects'],
        'max_attempts': workflow['max_attempts'],
        'steps': [{key: step[key] for key in ['id', 'operation', 'requires_confirmation'] if key in step}
                  for step in workflow['steps']],
    }


def validate_proposal(proposal, workflow, state=None):
    """校验建议边界；实际参数接纳、失效计算及业务检查仍由服务负责。"""
    if not isinstance(proposal, dict) or set(proposal) != {'decision', 'parameters', 'reason'}:
        raise ValueError('Proposal requires decision, parameters and reason only')
    changes = proposal['parameters']
    if (state or {}).get('relative_edit') and proposal['decision'] in ('thin_baffle','thicken_baffle'):
        if changes != {} or not isinstance(proposal['reason'], str):
            raise ValueError('Relative intent must not contain dimensions')
        return proposal
    if proposal['decision'] not in {'propose', 'stop'} or not isinstance(changes, dict) or not isinstance(proposal['reason'], str):
        raise ValueError('Invalid proposal types')
    if proposal['decision'] == 'stop':
        if changes:
            raise ValueError('Stop proposal cannot modify parameters')
        return proposal
    user_change = bool(state and state.get('proposal_purpose') == 'user_change')
    allowed_status = {'waiting_confirmation', 'completed'} if user_change else {'check_failed'}
    if state and (state['status'] not in allowed_status or len(changes) != 1):
        raise ValueError('Model change requires one parameter and an eligible reviewed/failed state')
    specs = workflow['parameters']
    if set(changes) - set(specs):
        raise ValueError('Unknown proposed parameter')
    for name, value in changes.items():
        spec = specs[name]
        flow.validate_parameter(name, spec, value, state['parameters'] if state else None)
    if state:
        name = next(iter(changes))
        if not user_change:
            failed_step = state['check']['step']
            if failed_step not in workflow['parameter_effects'][name]['affected_steps']:
                raise ValueError('Proposed parameter does not affect the failed step')
        candidate = {**state['parameters'], **changes}
        if candidate in state['attempts']:
            raise ValueError('Parameter candidate already attempted')
        if len(state['attempts']) >= workflow['max_attempts']:
            raise ValueError('Attempt budget exhausted')
    return proposal


def propose(*, endpoint, model, api_key, skill, requirement, workflow, state=None, allow_cloud=False, reviews=None):
    """本地与开发Qwen共用一次提案调用；不调用执行工具，不自动重试网络请求。"""
    properties = {}
    for name, spec in workflow['parameters'].items():
        limits = flow.parameter_limits(name, spec)
        if 'freeze' in spec and (state or spec['freeze']['at'] == 'default'):
            continue
        properties[name] = {'type':'number', **{'minimum' if k == 'min' else 'maximum': v for k, v in limits.items()}}
    decisions = ['propose','stop']
    if (state or {}).get('relative_edit'):
        decisions.extend(['thin_baffle','thicken_baffle'])
    schema = {'type': 'object', 'properties': {
        'decision': {'type': 'string', 'enum': decisions},
        'parameters': {'type': 'object', 'properties': properties, 'additionalProperties': False},
        'reason': {'type': 'string'}}, 'required': ['decision', 'parameters', 'reason'], 'additionalProperties': False}
    context = {'requirement': requirement, 'workflow': workflow_context(workflow), 'state': state}
    if reviews:
        context['previous_reviews'] = reviews
    result = _invoke(endpoint, model, api_key, skill, allow_cloud, context, 'propose_parameters', schema, 90)
    return validate_proposal(result, workflow, state)


def explain(*, endpoint, model, api_key, skill, outcome, allow_cloud=False):
    schema = {'type': 'object', 'properties': {
        'explanation': {'type': 'string'}, 'suggestion': {'type': 'string'},
        'action': {'type': 'string', 'enum': outcome['actions']}},
        'required': ['explanation', 'suggestion', 'action'], 'additionalProperties': False}
    return _invoke(endpoint, model, api_key, skill, allow_cloud,
                   {'mode': 'explain_result', 'outcome': outcome}, 'explain_result', schema, 12)


def _invoke(endpoint, model, api_key, skill, allow_cloud, context, tool, schema, timeout):
    address = urlparse(endpoint)
    local = address.hostname in {'localhost', '127.0.0.1', '::1'}
    if (not model or not address.hostname or address.username or address.password or address.query or address.fragment
            or address.scheme not in {'http', 'https'}):
        raise ValueError('Invalid model endpoint/model')
    if not local and (not allow_cloud or address.scheme != 'https'):
        raise ValueError('Public model endpoint requires HTTPS and explicit cloud authorization')
    payload = {'model': model, 'messages': [{'role': 'system', 'content': skill},
               {'role': 'user', 'content': json.dumps(context, ensure_ascii=False)}],
               'tools': [{'type': 'function', 'function': {'name': tool, 'parameters': schema}}],
               'tool_choice': {'type': 'function', 'function': {'name': tool}}}
    headers = {'Content-Type': 'application/json'}
    if not local and api_key:
        headers['Authorization'] = 'Bearer ' + api_key
    request = urllib.request.Request(endpoint.rstrip('/') + '/chat/completions',
        data=json.dumps(payload, ensure_ascii=False).encode('utf-8'), headers=headers)
    handlers = [_NoRedirect()]
    if local:
        handlers.append(urllib.request.ProxyHandler({}))
    with urllib.request.build_opener(*handlers).open(request, timeout=timeout) as response:
        message = json.load(response)['choices'][0]['message']
    calls = message.get('tool_calls') or []
    if len(calls) != 1 or calls[0]['function']['name'] != tool:
        raise ValueError('Model must return exactly one requested tool call')
    return json.loads(calls[0]['function']['arguments'])
