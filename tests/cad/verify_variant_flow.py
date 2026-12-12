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
from ai_cad.guide_chain import ordered_chain, match_edge, spoke_anchor_points
from tests.cad.verify_geometry_variants import final_guide_edges
from ai_cad.server import create_server, _service_instance
from ai_cad.steering_wheel import runtime
from clients.guide_selection import outline_order
from clients.plugin_panel import TaskClient


def guide_control(fixture, oracle, catalog, require_retained_split=False):
    """用对照件生成选择；只提交最终候选池的几何，不能以中间拆分结果代替。"""
    if require_retained_split and fixture['variant'] != 'G4':
        raise ValueError('Retained split verification requires G4')
    def resolve(ref):
        if fixture['variant']=='G4':
            return final_guide_edges(ref, catalog, fixture['cut_y_mm'])
        # G3 单侧形变保留原始采样序列，按变换后的三点筛选。
        points=[v*fixture['negative_y_ratio'] if i%3==1 and v<0 else v
                for i,v in enumerate(ref['samples_mm'])]
        matches=[edge for edge in catalog if all(math.dist(points[i:i+3],edge['samples_mm'][i:i+3]) < .001
                                                 for i in (0,3,6))]
        if len(matches)!=1:
            raise ValueError('Ambiguous G3 transformed samples')
        return matches
    choices, counts = {}, {}
    for name, group in oracle['guide_selections'].items():
        paths = [resolve(ref) for ref in group]
        counts[name] = [len(path) for path in paths]
        edges = ordered_chain([e for path in paths for e in path])
        if len({match_edge(edge,catalog) for edge in edges}) != len(edges):
            raise ValueError('Repeated G4 path edge')
        choices[name] = [{k:e[k] for k in ('samples_mm','length_mm')} for e in edges]
    topology = 'deformed'
    if fixture['variant']=='G4':
        topology = 'retained_split' if counts['twelve'][0]==2 else 'rejoined'
        if fixture.get('final_topology', topology) != topology:
            raise ValueError('G4 catalogue and control disagree')
    if require_retained_split and topology != 'retained_split':
        raise ValueError('G4 final surface rejoined the selected edge; retained split not verified')
    return choices, {'twelve_first':topology, 'edge_counts_per_reference':counts}


def spoke_control(group, catalog, ratio):
    """已知形变的对照测试。候选反向时同步换算端点，保留物理约束点。"""
    choice = {'edges': [], 'anchor_endpoints': copy.deepcopy(group['anchor_endpoints'])}
    for index, ref in enumerate(group['edges']):
        points = [v*ratio if i%3 == 1 and v < 0 else v for i,v in enumerate(ref['samples_mm'])]
        matches = [(edge, reverse) for edge in catalog for reverse in (False, True)
                   if all(math.dist(points[i:i+3], edge['samples_mm'][j:j+3]) < .001
                          for i,j in zip((0,3,6), (6,3,0) if reverse else (0,3,6)))]
        if len(matches) != 1:
            raise ValueError('Missing or ambiguous transformed spoke edge')
        edge, reverse = matches[0]
        choice['edges'].append({k:edge[k] for k in ('samples_mm','length_mm')})
        if reverse:
            for anchor in choice['anchor_endpoints']:
                if anchor['edge'] == index:
                    anchor['endpoint'] = 1 - anchor['endpoint']
    spoke_anchor_points(choice['edges'], choice['anchor_endpoints'])
    return choice


def select(folder, oracle, definition, connect, require_retained_split=False, *, output=None):
    fixture = runtime.read(folder/'result.json')
    if fixture['phase'] != 'catalogue_complete':
        raise ValueError('Incomplete fixture catalogue')
    ratio = fixture['negative_y_ratio']
    current = runtime.read(folder/'empty.json')
    source = current['sources'][current['bindings']['A面']['source']]
    original = oracle['sources'][oracle['bindings']['A面']['source']]
    if source != fixture['source'] or original['sha256'] != fixture['original_sha256']:
        raise ValueError('Fixture input or control version mismatch')
    digest = runtime.digest(folder/'edges.json')
    if fixture.get('catalog_sha256',digest) != digest:
        raise ValueError('Fixture geometry catalogue changed')
    catalog = outline_order(runtime.read(folder/'edges.json'))
    current['guide_selections'], evidence = guide_control(fixture, oracle, catalog, require_retained_split)
    if require_retained_split and ('catalog_sha256' not in fixture or 'final_path' not in fixture):
        raise ValueError('Retained split requires a saved catalogue with final path evidence')
    if evidence['twelve_first']=='retained_split':
        actual=current['guide_selections']['twelve'][:2]
        if len(fixture.get('final_path',[]))!=2 or any(match_edge(edge,actual)!=i
                                               for i,edge in enumerate(fixture['final_path'])):
            raise ValueError('G4 first two selected edges differ from the final split')
    evidence.update(catalog_sha256=digest, source_sha256=source['sha256'],
                    separate_datums=fixture.get('separate_datums', False))
    prepared, _ = input_bindings.compile_workflow(definition, **current)
    preview = input_catalog.section_curves(connect(), prepared)
    if preview['input_snapshot'] != prepared['input_snapshot']:
        raise ValueError('Section catalogue belongs to another input')
    curves = preview['candidates']
    if output is not None:
        # 保留完整求交候选，后续面板回放不借用另一件的闭环。
        path = output/'section-catalog.json'
        save(path, preview)
        evidence['section_catalog_sha256'] = runtime.digest(path)
        evidence['section_candidate_count'] = len(curves)

    def edge(item):
        return {k: item[k] for k in ('samples_mm','length_mm')}

    current['spoke_selections'] = {
        name: spoke_control(group, catalog, ratio)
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
    return current, evidence


def run(args):
    import pythoncom
    root = Path(__file__).resolve().parents[2]
    definition = runtime.read(root/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
    folder = args.fixture.resolve()/('flow-'+uuid4().hex)
    folder.mkdir()
    print(folder, flush=True)
    pythoncom.CoInitialize()
    try:
        current, evidence = select(folder.parent, runtime.read(args.oracle)['design_inputs'], definition,
                         lambda: cad_session.bound_connector({'pid':args.pid})(), args.require_retained_split,
                         output=folder)
    except Exception as error:
        save(folder/'selection-failure.json',{'technical_only':True,'error':str(error),
                                              'require_retained_split':args.require_retained_split})
        raise
    finally:
        pythoncom.CoUninitialize()
    save(folder/'guide-control.json', evidence)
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
                                             'rim_guide_readback':readback,'guide_control':evidence})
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
    parser.add_argument('--require-retained-split',action='store_true')
    parser.add_argument('--fixture',required=True,type=Path)
    parser.add_argument('--oracle',required=True,type=Path)
    parser.add_argument('--auto-confirm-technical',required=True,action='store_true')
    args = parser.parse_args()
    with _service_instance():
        run(args)
