"""真实模型/HTTP/CAD技术验收：新输入、固定Q06失败、同任务恢复；不是客户DS验收。"""
import argparse
import copy
import json
import os
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path

from ai_cad import model_adapter
from ai_cad.application import Application, save
from ai_cad.server import create_server, _service_instance
from ai_cad.steering_wheel import runtime
from clients.plugin_panel import TaskClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--input-request', type=Path, required=True)
    parser.add_argument('--env-file', type=Path, required=True)
    parser.add_argument('--allow-cloud', action='store_true')
    parser.add_argument('--auto-confirm-technical', action='store_true', required=True)
    parser.add_argument('--rule-recovery',action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    for line in args.env_file.read_text(encoding='utf-8-sig').splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    endpoint = os.environ.get('AI_CAD_MODEL_BASE_URL', os.environ.get('QWEN_BASE_URL', ''))
    model = os.environ.get('AI_CAD_MODEL_NAME', os.environ.get('QWEN_MODEL', ''))
    key = os.environ.get('AI_CAD_MODEL_API_KEY', os.environ.get('QWEN_API_KEY', ''))
    if not endpoint or not model:
        raise ValueError('Model endpoint and name required')
    skill = (root/'skills/steering-wheel-design/SKILL.md').read_text(encoding='utf-8')
    definition = runtime.read(root/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
    inputs = runtime.read(args.input_request)['design_inputs']
    for source in inputs['sources'].values():
        if runtime.digest(Path(source['path'])) != source['sha256']:
            raise ValueError('Technical input version changed')
    folder = root/'runs'/datetime.now().strftime('model-changed-input-%Y%m%d-%H%M%S')
    folder.mkdir()
    report = {'scope': 'Real model and registered CAD workflow on controlled scaled inputs; technical confirmation only; no customer or whole DS acceptance',
              'rule_recovery':args.rule_recovery, 'source_signature': runtime.execution_signature(), 'passed': False, 'decisions': [], 'stages': []}
    save(folder/'input-request.json', {'design_inputs': inputs, 'binding': {'pid': args.pid}})
    print(str(folder), flush=True)

    def proposer(**context):
        index = len(report['decisions'])
        save(folder/f'model-context-{index}.json', context)
        result = model_adapter.propose(endpoint=endpoint, model=model, api_key=key, skill=skill,
                                       allow_cloud=args.allow_cloud, **context)
        report['decisions'].append(result)
        save(folder/'result.json', report)
        return result

    with _service_instance():
        app = Application(folder/'service', {'armature': definition}, proposer=proposer)
        token = secrets.token_hex(32)
        server = create_server(app, token)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        client = TaskClient({'url': 'http://127.0.0.1:'+str(server.server_port), 'token': token},
                            {'pid': args.pid}, folder/'client.json')
        try:
            client.propose(workflow='armature', design_inputs=inputs,
                           requirement='使用已绑定的输入构建骨架，首次辐板厚度为9.0毫米，其余按默认值。若检查失败，暂停等待意见。'
                           if args.rule_recovery else '使用已绑定的新几何输入构建方向盘骨架。本轮仅为技术恢复测试，首次辐板厚度必须为9.0毫米，其他参数沿用默认。固定知识树Q06目标保持8.4毫米；检查失败后等待我的修改意见，不修改规则。')
            failed = None
            while True:
                if client.proposal_snapshot and client.proposal_snapshot['status'] == 'generating':
                    time.sleep(.3); client.refresh_proposal(); continue
                if client.proposal_snapshot and client.proposal_snapshot['status'] == 'ready':
                    proposal = client.proposal_snapshot['proposal']
                    defaults = {name: spec['default'] for name, spec in definition['parameters'].items()}
                    expected = {'baffle_thickness_mm': 8.4} if failed else {**defaults, 'baffle_thickness_mm': 9.0}
                    actual = proposal['parameters'] if failed else {**defaults, **proposal['parameters']}
                    if proposal['decision'] != 'propose' or actual != expected:
                        raise ValueError('Model did not follow the authorized technical candidate')
                    client.review_proposal('accept', '已授权技术测试候选；不修改检查规则')
                if not client.record:
                    raise ValueError('Proposal did not produce a task: '+str(client.proposal_snapshot['status']))
                snapshot = client.refresh()
                if client.record.get('pending'):
                    time.sleep(.5); continue
                state = snapshot.get('state')
                if not state:
                    raise ValueError('CAD command did not return a known task state')
                report['task_id'] = snapshot['task_id']
                stage = {'status': state['status'], 'revision': state['revision'], 'completed': state['completed']}
                report['stages'].append(stage)
                save(folder/f"stage-{state['revision']}.json", snapshot)
                save(folder/'result.json', report)
                print(json.dumps(stage), flush=True)
                if state['status'] == 'waiting_confirmation':
                    client.confirm('user-authorized-automatic-technical-confirmation')
                elif state['status'] == 'check_failed' and failed is None:
                    if state['parameters']['baffle_thickness_mm'] != 9.0 or state['check']['id'] != 'Q06.baffle_thickness':
                        raise ValueError('Unexpected failing candidate')
                    failed = copy.deepcopy(state)
                    report['failed_check'] = state['check']
                    client.propose(workflow='armature', task_id=snapshot['task_id'], expected_revision=state['revision'],
                                   **({'requirement':'根据本次失败报告，选择有固定依据的单参数恢复方案。依据不足时停止。','rule_recovery':True}
                                      if args.rule_recovery else {'requirement':'按本阶段检查报告将辐板厚度改回8.4毫米，在同一任务继续。只修改这一参数，保持知识树固定判据，执行器计算局部回退。'}))
                elif state['status'] == 'completed':
                    if failed is None or len(report['decisions']) != 2:
                        raise ValueError('Expected failed-check recovery was not exercised')
                    retained = set(state['recovery']['retained'])
                    retained_outputs = [step['output'] for step in state['flow']['steps'] if step['id'] in retained]
                    report['retained_steps'] = sorted(retained)
                    report['retained_outputs_unchanged'] = all(state['outputs'][name] == failed['outputs'][name] for name in retained_outputs)
                    report['task'] = snapshot
                    report['inputs_unchanged'] = all(runtime.digest(Path(s['path'])) == s['sha256'] for s in inputs['sources'].values())
                    report['passed'] = report['retained_outputs_unchanged'] and report['inputs_unchanged']
                    if not report['passed']:
                        raise ValueError('Retained outputs or source inputs changed')
                    break
                else:
                    raise ValueError('Unexpected terminal state: '+state['status'])
        except Exception as error:
            report['error'] = type(error).__name__
            raise
        finally:
            save(folder/'result.json', report)
            server.shutdown(); server.server_close(); app.close()
            print(json.dumps({'report': str(folder/'result.json'), 'passed': report['passed']}), flush=True)


if __name__ == '__main__':
    main()
