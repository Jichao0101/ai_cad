"""按明确给出的运行目录做离线评测，只读原记录，按原流程版本分组。"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def checked_file(folder, name, expected):
    path = (folder / name).resolve()
    if path.parent != folder:
        raise ValueError('运行文件越界')
    with path.open('rb') as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024*1024), b''):
            digest.update(block)
        if digest.hexdigest() != expected:
            raise ValueError('文件摘要不符：' + path.name)
        if path.suffix.lower() == '.json':
            stream.seek(0)
            return json.load(stream)


def verify_completion(folder, state, steps):
    outputs = state['outputs']
    if not steps or len(state['completed']) != len(steps) or set(state['completed']) != set(steps):
        raise ValueError('完成记录与登记步骤不一致')
    for name, spec in state['flow']['external_objects'].items():
        if outputs[name]['sha256'] != spec['sha256']:
            raise ValueError('输入与冻结版本不一致')
    for record in outputs.values():
        checked_file(folder, record['file'], record['sha256'])
    for name, step in steps.items():
        output = outputs[step['output']]
        if not any(e['step'] == name and e['phase'] == 'output_registered'
                   and e['sha256'] == output['sha256'] and e['file'] == output['file']
                   for e in state['executions']):
            raise ValueError('产物缺少登记记录：' + name)
        if step.get('checks') or name in state.get('check_reports', {}):
            record = state['check_reports'][name]
            report = checked_file(folder, record['file'], record['sha256'])
            if (report['step'] != name or report['run_id'] != state['run_id']
                    or report['output'] != output or report['passed'] is not True
                    or record['passed'] is not True or not report['results']
                    or any(r['passed'] is not True for r in report['results'])):
                raise ValueError('工序检查记录不一致：' + name)
        if step.get('requires_confirmation'):
            gate = state['confirmations'][name]
            report = checked_file(folder, gate['report'], gate['fingerprint'])
            if (report['run_id'] != state['run_id'] or report['step'] != step or report['output'] != output
                    or report['inputs'] != {k:outputs[v] for k,v in step['inputs'].items()}):
                raise ValueError('阶段确认与当前运行不符：' + name)


def engineering(state):
    report = state.get('engineering_report') or {}
    results = report.get('results', [])
    expected = state['flow'].get('engineering_checks', [])
    if (not expected or report.get('run_id') != state['run_id'] or report.get('revision') != state['revision']
            or sorted(r['id'] for r in results) != sorted(expected)):
        return {'assessment':'pending', 'reason':'工程报告缺失、过期或检查组不全'}
    groups = {r['id']:r['status'] for r in results}
    rules = [rule for r in results for rule in r.get('rule_results', [])]
    statuses = [*groups.values(), *(rule['status'] for rule in rules)]
    assessment = 'pending'
    if 'failed' in statuses:
        assessment = 'failed'
    elif (state['status']=='completed' and all(status == 'passed' for status in statuses) and not report.get('scope_gaps')
          and not state['flow'].get('scope_gaps') and state.get('ds_status') == report.get('ds_status') == 'passed'):
        assessment = 'passed'
    return {'assessment':assessment, 'groups':groups, 'rules':[
        {k:r[k] for k in ('id','status','target_mm','actual_mm','deviation_mm','scope') if k in r}
        for r in rules]}


def summarize(folder):
    folder = Path(folder).resolve()
    path = folder/'state.json'
    raw = path.read_bytes()
    state = json.loads(raw)
    definition = state['flow']
    if definition['id'] != 'real-design-inputs-generated-armature' or definition.get('fixture_only'):
        raise ValueError('仅接受真实输入骨架流程的运行记录')
    if fingerprint(definition) != state['flow_signature']:
        raise ValueError('流程摘要不符')
    steps = {step['id']:step for step in definition['steps']}
    gates = [name for name,s in steps.items() if s.get('requires_confirmation')]
    reference = Path(__file__).resolve().parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json'
    registered = json.loads(reference.read_text(encoding='utf8'))
    if (len(steps) != len(definition['steps'])
            or list(steps) != [s['id'] for s in registered['steps']]
            or gates != [s['id'] for s in registered['steps'] if s.get('requires_confirmation')]):
        raise ValueError('工序或阶段出口与登记骨架范围不一致')
    if any(spec.get('freeze',{}).get('at','start') not in ('start','default')
           for spec in definition['parameters'].values()):
        raise ValueError('未知冻结方式')
    attempts = state['attempts']
    frozen = {name:spec['default'] if spec['freeze']['at']=='default' else attempts[0][name]
              for name,spec in definition['parameters'].items() if 'freeze' in spec}
    if any(a[name] != value for a in attempts for name,value in frozen.items()):
        raise ValueError('冻结项发生变化')
    if state['parameters'] != attempts[-1]:
        raise ValueError('当前参数与末次尝试不一致')
    group = fingerprint([state['execution_signature'],state['flow_signature'],frozen,gates])
    reviewed = definition.get('input_snapshot',{}).get('selection_review')
    selections = None if not reviewed else {
        'groups_by_method':dict(Counter(r['method'] for r in reviewed.values())),
        'recorded_choices':sum(len(r['choices']) for r in reviewed.values())}
    calls = state.get('executions',[])
    if any(e['step'] not in steps or not 1 <= e['attempt'] <= len(attempts) for e in calls):
        raise ValueError('调用与工序或尝试编号不符')
    counts = Counter(e['step'] for e in calls)
    repeated = {k:v-1 for k,v in counts.items() if v>1}
    status = state['status']
    if status == 'completed':
        if not definition['external_objects'] or any(e['phase'] in ('in_flight','returned') for e in calls):
            raise ValueError('缺少输入或调用尚未登记完成')
        verify_completion(folder,state,steps)
    if path.read_bytes() != raw:
        raise ValueError('运行记录读取期间发生变化')
    return dict(run_id=state['run_id'],revision=state['revision'],state_sha256=hashlib.sha256(raw).hexdigest(),
                cohort=group,execution_signature=state['execution_signature'],flow_signature=state['flow_signature'],
                input_sha256={k:v['sha256'] for k,v in definition['external_objects'].items()},
                frozen=frozen,required_gates=gates,confirmed=list(state.get('confirmations',{})),
                status=status,failed_step=state.get('failed_step'),selection_review=selections,
                attempts=len(attempts),changed_parameters=[
                    sorted(k for k in cur if prev[k]!=cur[k]) for prev,cur in zip(attempts,attempts[1:])],
                recorded_calls=len(calls),later_attempt_calls=sum(e['attempt']>1 for e in calls),
                repeated_calls=sum(repeated.values()),repeated_steps=repeated,engineering=engineering(state))


def evaluate(folders):
    runs = [summarize(f) for f in folders]
    if not runs or len({r['run_id'] for r in runs}) != len(runs):
        raise ValueError('请提供非空且运行 ID 唯一的样本')
    cohorts = defaultdict(list)
    for row in runs:
        cohorts[row['cohort']].append(row)
    summary = {}
    for key,rows in cohorts.items():
        states = Counter(r['status'] for r in rows)
        terminal = sum(states[k] for k in ('completed','execution_error','check_failed'))
        summary[key] = dict(statuses=dict(states),pending=len(rows)-terminal,
                            technical_completion=states['completed']/terminal if terminal else None,
                            engineering=dict(Counter(r['engineering']['assessment'] for r in rows)))
    return {'scope':'按执行版本、流程快照、冻结值及阶段出口分组。技术完成率分母仅计完成、技术错误、检查失败。'
                    '重复调用按同运行同一步骤的额外调用记录计数。选区记录缺失为未知。历史样本不做候选排名。',
            'cohorts':summary,'runs':runs}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders',type=Path,nargs='+')
    print(json.dumps(evaluate(parser.parse_args().folders),ensure_ascii=False,indent=2,allow_nan=False))
