"""只读解释。模型仅接收投影后的事实，建议不进入执行请求或确认指纹。"""
import copy
import math
import re


def thickness(state):
    report = state.get('engineering_checks') or state.get('engineering_report') or {}
    for item in report.get('results', []):
        for rule in item.get('rule_results', []):
            if rule.get('id') == 'Q06.baffle_thickness' and rule.get('source_cells') in ('V45','本轮辐板厚度'):
                return {k: rule[k] for k in ('id', 'target_mm', 'actual_mm', 'status', 'source_cells') if k in rule}
    from .steering_wheel.checks import baffle_check_facts
    for row in (state.get('check') or {}).get('results', []):
        if facts := baffle_check_facts(row):
            return facts
    return {}


def proposal_result(record):
    proposal = record['proposal']
    accepted = proposal['decision'] == 'propose'
    return dict(kind='proposal', status=proposal['decision'], purpose=record['purpose'],
                code=record.get('reason_code', 'candidate' if accepted else 'clarification_needed'),
                direction=record.get('direction'), thickness=record.get('thickness', {}),
                policy=record.get('policy', {}), parameters=proposal['parameters'], unsupported=record.get('unsupported_features', []),
                actions=['review_candidate'] if accepted else ['clarify'])


def stage_result(review):
    s = review['state']
    status = s['status']
    check = s.get('check') or {}
    report = s.get('engineering_report') or {}
    pending = s.get('pending_parameter') or {}
    fields = ('id', 'measurement', 'unit', 'actual', 'value', 'minimum', 'maximum', 'passed')
    result = dict(kind='stage', status=status, completed_count=len(s.get('completed', [])),
                  step=pending.get('step') or (s.get('pending_confirmation') or {}).get('step')
                       or s.get('failed_step') or check.get('step'),
                  pending={k: pending[k] for k in ('parameter', 'label', 'unit') if k in pending},
                  input_issues=[i.get('category') for i in s.get('input_issues', [])],
                  checks=[{k:r[k] for k in fields if k in r} for r in check.get('results', [check]) if r],
                  thickness=thickness(s), ds_status=report.get('ds_status', 'unknown'),
                  engineering=[{'id':r.get('id'), 'status':r.get('status')} for r in report.get('results', [])],
                  actions=['read_report'])
    kinds = {r.get('kind') for r in review['reports']}
    recovery = next((r.get('available_command') for r in review['reports']
                     if r.get('kind') == 'execution_recovery'), None)
    if 'report_export' in kinds:
        result.update(issue='export_failed', actions=['republish'])
    elif 'stage_presentation' in kinds:
        result.update(issue='presentation_failed', actions=['present'])
    elif status == 'execution_error' and recovery in ('reconcile', 'retry'):
        result['actions'].append(recovery)
    elif status == 'waiting_parameter':
        result['actions'] = ['clarify']
    elif status == 'needs_input':
        result['actions'] = ['select_inputs']
    elif status == 'waiting_confirmation':
        result['actions'].append('review_stage')
    elif status == 'check_failed' and 'rule_recovery' in kinds:
        result['actions'].append('review_recovery')
    return result


def _numbers(value):
    if isinstance(value, dict):
        return set().union(*map(_numbers, value.values()))
    if isinstance(value, list):
        return set().union(*map(_numbers, value))
    if type(value) in (int, float) and math.isfinite(value):
        return {value}
    return set()


def present(outcome, explainer):
    """仅做展示校验。解释不可用时保留原始状态和客户端离线提示。"""
    fallback = dict(outcome=outcome, source='fallback')
    if not explainer:
        return fallback
    try:
        reply = explainer(outcome=copy.deepcopy(outcome))
        if not isinstance(reply, dict) or set(reply) != {'action', 'explanation', 'suggestion'}:
            return fallback
        if reply['action'] not in outcome['actions']:
            return fallback
        for field in ('explanation', 'suggestion'):
            text = reply[field]
            if not isinstance(text, str) or not text.strip() or len(text) > 350:
                return fallback
            if re.search(r'功能调用|已自动确认|DS\s*(已)?(全部)?通过|https?://|[A-Za-z]:[\\/]', text, re.I):
                return fallback
            for number in re.findall(r'(?<![A-Za-z0-9.])[-+]?\d+(?:\.\d+)?', text):
                if not any(math.isclose(float(number), x, abs_tol=1e-6, rel_tol=0) for x in _numbers(outcome)):
                    return fallback
        return dict(outcome=outcome, source='model', **reply)
    except Exception:
        return fallback
