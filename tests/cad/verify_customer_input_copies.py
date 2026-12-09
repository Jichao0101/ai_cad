"""标准V5多源输入验收：NewFrom建立两个独立副本，改备注参数后运行四步基准链。

副本仍采用样件几何，只验证文件身份、跨文件角色导入和保存链，不证明新拓扑适配。
原件不修改、不关闭；测试副本在任务期间保持打开以覆盖标识冲突。不调用模型。
"""
import argparse
import json
import time
import uuid
from datetime import datetime
from pathlib import Path

from ai_cad import cad_session
from ai_cad.application import Application
from ai_cad.steering_wheel import runtime


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', required=True, type=int)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    definition = json.loads((root/'src/ai_cad/steering_wheel/workflows/reference_basis_flow.json').read_text(encoding='utf-8'))
    source = Path(definition['external_objects']['design_source']['path'])
    original_hash = runtime.digest(source)
    folder = root/'runs'/datetime.now().strftime('customer-multisource-%Y%m%d-%H%M%S')
    folder.mkdir()
    report = {'scope': 'changed file identity, unchanged sample geometry', 'source_sha256': original_hash,
              'ds_status': 'not_evaluated'}
    app = cad_session.bound_connector({'pid': args.pid})()
    sources = {}
    opened_inputs = []
    try:
        for identity in ('surface_points', 'column'):
            target = folder/(identity+'.CATPart')
            document = app.Documents.NewFrom(str(source))
            try:
                document.Part.Parameters.CreateString('AI_CAD_Input_Test', identity+'-'+uuid.uuid4().hex)
                document.SaveAs(str(target))
            finally:
                document.Close()
            current = runtime.digest(target)
            if current == original_hash:
                raise ValueError('Test copy must differ from the reference file')
            sources[identity] = {'path': str(target), 'sha256': current, 'unit': 'mm', 'coordinate_system': 'design_global'}
        for source_record in sources.values():
            opened_inputs.append(app.Documents.Open(source_record['path']))
        report['inputs_open_during_task'] = [str(document.FullName) for document in opened_inputs]
        bindings = {}
        for role, spec in definition['input_roles'].items():
            bindings[role] = {'source': 'column' if role == '管柱轴线' else 'surface_points',
                              'object_path': definition['external_objects'][spec['asset']]['objects'][spec['binding']]}
        report['sources'] = sources
        request = {'request_id': uuid.uuid4().hex, 'command': 'start', 'workflow': 'basis',
                   'binding': {'pid': args.pid}, 'parameters': {}, 'design_inputs': {'sources': sources, 'bindings': bindings}}
        (folder/'request.json').write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding='utf-8')
        service = Application(folder/'service', {'basis': definition})
        try:
            service.submit(request)
            print(json.dumps({'folder': str(folder), 'request_id': request['request_id']}, ensure_ascii=False), flush=True)
            while True:
                receipt = service.receipt(request['request_id'])
                if receipt['phase'] not in {'accepted', 'running'}:
                    break
                time.sleep(1)
            report['receipt'] = receipt
            report['task'] = service.inspect(request['request_id'])
            state = report['task']['state']
            report['passed'] = receipt['phase'] == 'returned' and state['status'] in {'waiting_confirmation', 'completed'} and len(state['completed']) == len(definition['steps'])
            if not report['passed']:
                raise ValueError('Basis flow did not complete; inspect persisted report')
            report['open_inputs_preserved'] = all(
                str(app.Documents.Item(document.Name).FullName) == source_record['path'] and document.Saved
                and runtime.digest(Path(source_record['path'])) == source_record['sha256']
                for document, source_record in zip(opened_inputs, sources.values()))
            if not report['open_inputs_preserved']:
                raise ValueError('Open input document or file changed')
        finally:
            service.close()
    except Exception as error:
        report['error'] = str(error)
        raise
    finally:
        # 仅关闭测试自行打开的副本，用户原件始终不在此列表。
        for document in reversed(opened_inputs):
            document.Close()
        report['original_unchanged'] = runtime.digest(source) == original_hash
        (folder/'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(str(folder/'result.json'), flush=True)


if __name__ == '__main__':
    from ai_cad.server import _service_instance
    # 显式CAD验收也不能绕过已安装服务的会话互斥。
    with _service_instance():
        main()
