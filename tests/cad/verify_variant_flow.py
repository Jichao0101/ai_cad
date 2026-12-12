"""技术对照。用已知变换模拟选择，按面板顺序排列后走 HTTP，独立于模型。"""
import argparse
import copy
import math
import secrets
import threading
import time
from pathlib import Path
from uuid import uuid4

from ai_cad import input_bindings, input_catalog, cad_session
from ai_cad.application import Application, save
from ai_cad.guide_chain import ordered_chain
from ai_cad.server import create_server, _service_instance
from ai_cad.steering_wheel import runtime
from clients.guide_selection import outline_order
from clients.plugin_panel import TaskClient


def select(folder, oracle, definition, app):
    fixture = runtime.read(folder/'result.json')
    assert fixture['phase'] == 'catalogue_complete'
    ratio = fixture['negative_y_ratio']
    current = runtime.read(folder/'empty.json')
    catalog = outline_order(runtime.read(folder/'edges.json'))
    prepared, _ = input_bindings.compile_workflow(definition, **current)
    preview = input_catalog.section_curves(app, prepared)
    curves = preview['candidates']

    def edge(item):
        return {k: item[k] for k in ('samples_mm','length_mm')}

    def directed_index(reference):
        points = [v*ratio if i%3 == 1 and v < 0 else v for i,v in enumerate(reference['samples_mm'])]
        matches = [i for i,e in enumerate(catalog) if all(
            math.dist(points[j:j+3],e['samples_mm'][j:j+3]) < .001 for j in (0,6))]
        if len(matches) != 1:
            raise ValueError('Ambiguous transformed endpoints')
        return matches[0]

    current['guide_selections'] = {
        name: ordered_chain([edge(catalog[i]) for i in sorted(map(directed_index, refs))])
        for name,refs in oracle['guide_selections'].items()}
    current['spoke_selections'] = {
        name: {'edges':[edge(catalog[directed_index(ref)]) for ref in group['edges']],
               'anchor_endpoints':copy.deepcopy(group['anchor_endpoints'])}
        for name,group in oracle['spoke_selections'].items()}
    def section(reference):
        # 测试真值按固定截面位置复核，生产执行仍使用本次候选原始精度。
        matches = [e for e in curves if abs(e['length_mm']-reference['length_mm']) < .001
                   and math.dist(e['samples_mm'], reference['samples_mm']) < .001]
        if len(matches) != 1:
            raise ValueError('Ambiguous section control')
        return edge(matches[0])

    current['section_selections'] = {
        name: section(reference)
        for name,reference in oracle['section_selections'].items()}
    return current


def run(args):
    import pythoncom
    root = Path(__file__).resolve().parents[2]
    definition = runtime.read(root/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
    folder = args.fixture.resolve()/('flow-'+uuid4().hex)
    folder.mkdir()
    print(folder, flush=True)
    pythoncom.CoInitialize()
    try:
        current = select(folder.parent, runtime.read(args.oracle)['design_inputs'], definition,
                         cad_session.bound_connector({'pid':args.pid})())
    finally:
        pythoncom.CoUninitialize()
    save(folder/'input-request.json', {'design_inputs':current})
    app = Application(folder/'service', {'armature': definition})
    token = secrets.token_hex(32)
    server = create_server(app, token)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = TaskClient({'url':'http://127.0.0.1:'+str(server.server_port),'token':token},
                        {'pid':args.pid},folder/'client.json')
    failed = None
    try:
        client.submit('start',workflow='armature',parameters={'baffle_thickness_mm':9.0},design_inputs=current)
        while True:
            snapshot = client.refresh()
            if snapshot['receipt']['phase']=='interrupted_unknown':
                raise RuntimeError('Unknown outcome; reconcile before retry')
            if client.record.get('pending'):
                time.sleep(.5)
                continue
            state = snapshot['state']
            save(folder/'result.json',snapshot)
            print(state['status'],state['revision'],state.get('failed_step'),flush=True)
            if state['status']=='waiting_confirmation':
                client.confirm('user-authorized-automatic-technical-confirmation')
            elif state['status']=='check_failed' and failed is None and state['check']['id']=='Q06.baffle_thickness':
                failed = state
                client.submit('resume',expected_revision=state['revision'],parameter_changes={'baffle_thickness_mm':8.4})
            elif state['status']=='completed':
                assert failed and len(state['confirmations']) == 4 and len(state['completed']) == 23
                retained = state['recovery']['retained']
                assert len(retained)==16
                for step in state['flow']['steps']:
                    if step['id'] in retained:
                        key = step['output']
                        assert state['outputs'][key] == failed['outputs'][key]
                guide_step=next(step for step in state['flow']['steps'] if step['operation']=='rim_guides')
                readback=state['outputs'][guide_step['output']]['measurements']
                assert readback['reopened_verified'] and readback['up_to_date']
                assert readback['guides'].keys()==current['guide_selections'].keys()
                for role, selection in current['guide_selections'].items():
                    guide=readback['guides'][role]
                    assert guide['constraint_count']==len(selection)
                    for i, tip in zip((0,6),guide['trim_endpoints_mm'],strict=True):
                        assert math.dist(guide['samples_mm'][i:i+3],tip)<=.001
                assert snapshot['receipt']['presentation']['up_to_date']
                input_bindings.verify(state['flow']['input_snapshot'])
                save(folder/'verified.json',{'technical_only':True,'task_id':snapshot['task_id'],
                                             'retained':retained,'revision':state['revision'],
                                             'rim_guide_readback':readback})
                return
            else:
                raise RuntimeError('Inspect first failure in result.json')
    finally:
        server.shutdown()
        server.server_close()
        app.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid',required=True,type=int)
    parser.add_argument('--fixture',required=True,type=Path)
    parser.add_argument('--oracle',required=True,type=Path)
    parser.add_argument('--auto-confirm-technical',required=True,action='store_true')
    with _service_instance():
        run(parser.parse_args())
