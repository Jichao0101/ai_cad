"""在标准 V5 对照空选区交互和已知变换两种输入。共用 HTTP、四阶段和改参验收。"""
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


def retained_portions(fixture, catalog):
    """按重开的 A 面复核切口，既要保留两段，也要排除竞争路径。"""
    from ai_cad.guide_chain import chain_geometry, ends
    path = fixture.get('final_path', [])
    if len(path) != 2:
        raise ValueError('Missing two final G4 portions')
    ordered, (top, bottom) = chain_geometry(path)
    cut = fixture['cut_y_mm']
    if (top[1] - cut) * (bottom[1] - cut) >= 0:
        raise ValueError('G4 guide does not cross the cutting plane')
    seam = max(ends(ordered[0]), key=lambda point: math.dist(point, top))
    reference = {'samples_mm':[*top, *seam, *bottom], 'length_mm':fixture['original_length_mm']}
    actual = final_guide_edges(reference, catalog, cut)
    expected = [match_edge(edge, catalog) for edge in ordered]
    if [match_edge(edge, catalog) for edge in actual] != expected:
        raise ValueError('Reopened surface does not retain the G4 split')
    return expected


def panel_choices(catalog, current, prepared, connect, output, chooser, required_split=None):
    """复用插件选区窗口。仅从已绑定的文件和对象出发，用户取消即停止。"""
    review = {}
    def pick(key, candidates, **options):
        choice = chooser(candidates, review=review, **options)
        if choice is None:
            raise ValueError('Selection cancelled: ' + key)
        current[key] = choice
        save(output/'selection-progress.json', {'confirmed':current, 'selection_review':review})

    pick('guide_selections', catalog)
    guides = current['guide_selections']
    if required_split is not None:
        selected = [match_edge(edge, catalog) for edge in guides['twelve'][:2]]
        if selected != required_split:
            raise ValueError('Selected G4 guide does not retain both split portions')
    pick('spoke_selections', catalog, spoke_boundaries=True, guides=guides)
    curves, evidence = section_catalogue(prepared, connect, output)
    pick('section_selections', curves, sections=True, guides=guides)
    current['selection_review'] = review
    return evidence


def section_catalogue(prepared, connect, output):
    preview = input_catalog.section_curves(connect(), prepared)
    if preview['input_snapshot'] != prepared['input_snapshot']:
        raise ValueError('Section catalogue belongs to another input')
    curves = preview['candidates']
    evidence = {'section_candidate_count':len(curves)}
    if output is not None:
        path = output/'section-catalog.json'
        save(path, preview)
        evidence['section_catalog_sha256'] = runtime.digest(path)
    return curves, evidence


def verify_section_evidence(path, digest, state):
    """仅用本次输入的完整候选核对选择，再核对该次提取的有向读回。"""
    from ai_cad.steering_wheel import section_sources
    if runtime.digest(path) != digest:
        raise ValueError('Section catalogue changed after selection')
    preview = runtime.read(path)
    frozen = state['flow']['input_snapshot']
    snapshot = preview['input_snapshot']
    if (any(snapshot[key] != frozen[key] for key in ('sources','bindings','required_roles'))
            or any(value != frozen.get(key) for key,value in snapshot.items())
            or preview['roles'] != list(section_sources.CURVE_NAMES)):
        raise ValueError('Section catalogue belongs to another input or role set')
    selected = frozen['section_selections']
    section_sources.validate_curves(selected)
    pool = preview['candidates']
    indices = {key:match_edge(edge,pool) for key,edge in selected.items()}
    section_sources.verify_directed_curves(selected,{key:pool[i] for key,i in indices.items()})
    source = state['outputs']['section_sources_part']
    section_sources.verify_directed_curves(selected, section_sources.source_snapshot(source))
    return {'catalogue_sha256':digest, 'candidate_count':len(pool),
            'index_by_role':indices, 'section_sources_sha256':source['sha256']}


def from_empty(folder, definition, connect, require_retained_split, output, chooser):
    fixture = runtime.read(folder/'result.json')
    current = runtime.read(folder/'empty.json')
    if fixture['phase'] != 'catalogue_complete' or set(current) != {'sources','bindings'}:
        raise ValueError('Expected completed fixture and empty geometry selections')
    source = current['sources'][current['bindings']['A面']['source']]
    if source != fixture['source']:
        raise ValueError('Fixture input version mismatch')
    if require_retained_split and (fixture['variant'] != 'G4' or fixture.get('final_topology') != 'retained_split'):
        raise ValueError('Retained split verification requires a split G4 final surface')
    # 同一输入的七个对象已绑定。重新读取候选，编号与控件使用的文件次序一致。
    from ai_cad.steering_wheel.design_inputs import symmetry_spec
    names = {key:f'source_{i}' for i,key in enumerate(current['sources'])}
    current = {'sources':{names[key]:asset for key,asset in current['sources'].items()},
               'bindings':{key:{**item,'source':names[item['source']]} for key,item in current['bindings'].items()}}
    prepared, _ = input_bindings.compile_workflow(definition, **current)
    preview = {**prepared['input_snapshot'], 'symmetry':symmetry_spec(definition)}
    surface = {**current['bindings']['A面'], 'sha256':source['sha256']}
    paths = [asset['path'] for asset in current['sources'].values()]
    result = input_catalog.inspect(connect(),paths,surface,preview)['surface_edges']
    if any(result[k] != value for k,value in surface.items()):
        raise ValueError('Surface catalogue belongs to another input')
    save(output/'surface-catalog.json',result)
    digest = runtime.digest(output/'surface-catalog.json')
    catalog = result['candidates']
    split = retained_portions(fixture, catalog) if require_retained_split else None
    evidence = panel_choices(catalog, current, prepared, connect, output, chooser, split)
    input_bindings.compile_design_request(definition,current)
    evidence.update(mode='empty_panel', catalog_sha256=digest, source_sha256=source['sha256'],
                    variant=fixture['variant'], require_retained_split=require_retained_split,
                    separate_datums=fixture.get('separate_datums',False),
                    selection_review=current['selection_review'])
    return current,evidence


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
    curves, details = section_catalogue(prepared, connect, output)
    evidence.update(details, mode='known_control')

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


def verify_bridge_evidence(snapshot, previous=None):
    """轮圈出口校验两份当前产物，并保留各端面和关联点，供恢复后复核。"""
    from ai_cad.steering_wheel import rim_end_sections
    state = snapshot['state']
    root = Path(snapshot['runtime_root']).resolve()
    folder = (root / state['run_id']).resolve()
    if folder.parent != root:
        raise ValueError('Unexpected run folder')
    records = {}
    for key in ('rim_end_sections_part', 'rim_bridges_part'):
        record = state['outputs'][key]
        path = (folder / record['file']).resolve()
        if path.parent != folder or path.suffix.lower() != '.catpart' or runtime.digest(path) != record['sha256']:
            raise ValueError('Invalid rim evidence file: ' + key)
        records[key] = {k:record[k] for k in ('file','sha256')}
    caps = state['outputs']['rim_end_sections_part']['measurements']
    if caps.get('reopened_verified') is not True or caps['end_count'] != 4:
        raise ValueError('Missing reopened rim cap evidence')
    ends = caps['end_sections']
    if set(ends) != {f'Rim{clock}_{end}' for clock,_,end in rim_end_sections.ENDS}:
        raise ValueError('Incomplete rim end sections')
    if previous is not None:
        rim_end_sections.verify_reopened(previous['reopened_end_sections'], ends)
    loft = state['outputs']['rim_bridges_part']['measurements']
    points = loft['closing_points']
    if (set(loft['bridges']) != {'Bridge12To9','Bridge9To6'} or set(points) != set(ends)
            or len({row['source_reference'] for row in points.values()}) != 4):
        raise ValueError('Incomplete bridge closure evidence')
    for name, row in points.items():
        xyz = row['coordinates_mm']
        if (not row['source_reference'] or row['loft_closing_reference'] != name+'_ClosingPoint'
                or row['offset_mm'] != [0,0,0] or len(xyz) != 3 or not all(map(math.isfinite, xyz))):
            raise ValueError('Invalid associated closing point: ' + name)
    evidence = {'run_id':state['run_id'], 'files':records, 'reopened_end_sections':ends,
            'closing_points':points, 'bridges':loft['bridges']}
    if previous is not None and previous != evidence:
        raise ValueError('Rim evidence changed after resuming')
    return evidence


def run(args):
    import pythoncom
    root = Path(__file__).resolve().parents[2]
    definition = runtime.read(root/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
    folder = args.fixture.resolve()/('flow-'+uuid4().hex)
    folder.mkdir()
    print(folder, flush=True)
    pythoncom.CoInitialize()
    try:
        def connect():
            return cad_session.bound_connector({'pid':args.pid})()
        if args.panel_selection:
            import tkinter as tk
            from functools import partial
            from clients.guide_selection import choose
            window = tk.Tk()
            window.title('AI CAD · 选区技术验证')
            tk.Label(window, text='请依次核对引导边、辐条边和截交曲线。确认后将自动执行技术测试。',padx=16,pady=16).pack()
            window.update_idletasks()
            try:
                current, evidence = from_empty(folder.parent, definition, connect,
                    args.require_retained_split, folder, partial(choose,window))
            finally:
                window.destroy()
        else:
            current, evidence = select(folder.parent, runtime.read(args.oracle)['design_inputs'],
                                       definition, connect, args.require_retained_split, output=folder)
    except Exception as error:
        save(folder/'selection-failure.json',{'technical_only':True,'error':str(error),
                                              'panel_selection':args.panel_selection,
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
    bridge_evidence = None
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
            if not state or snapshot['receipt']['phase'] != 'returned':
                raise RuntimeError('Command did not return a stage. Inspect result.json')
            if any(r.get('status') in {'write_failed','display_failed'} for r in snapshot['reports']):
                raise RuntimeError('Review the failed export or stage presentation before continuing')
            print(state['status'],state['revision'],state.get('failed_step'),flush=True)
            if state['status']=='waiting_confirmation':
                if state['completed'][-1] == 'rim_finish':
                    bridge_evidence = verify_bridge_evidence(snapshot)
                    save(folder/'rim-bridge-evidence.json', {'technical_only': True,
                         'revision':state['revision'], 'task_id':snapshot['task_id'], **bridge_evidence})
                client.confirm('user-authorized-automatic-technical-confirmation')
            elif state['status']=='check_failed' and failed is None and state['check']['id']=='Q06.baffle_thickness':
                failed = state
                client.submit('resume',expected_revision=state['revision'],parameter_changes={'baffle_thickness_mm':8.4})
            elif state['status']=='completed':
                assert failed and len(state['confirmations']) == 4 and len(state['completed']) == 23
                if bridge_evidence is None:
                    raise ValueError('Missing rim approval stage evidence')
                verify_bridge_evidence(snapshot, bridge_evidence)
                retained = state['recovery']['retained']
                assert retained == [step['id'] for step in state['flow']['steps'][:16]]
                for step in state['flow']['steps']:
                    if step['id'] in retained:
                        key = step['output']
                        assert state['outputs'][key] == failed['outputs'][key]
                sections = verify_section_evidence(folder/'section-catalog.json',
                                                   evidence['section_catalog_sha256'], state)
                offsets = {}
                for clock in ('12','6'):
                    record = state['outputs']['section'+clock+'_offsets_part']
                    values = record['measurements']
                    if (values.get('reopened_verified') is not True or values['offset_count'] != 5
                            or values['section_sources_sha256'] != state['outputs']['section_sources_part']['sha256']
                            or [row['source'] for row in values['curves']] !=
                               [f'Section{clock}Source{i}' for i in range(1,6)]):
                        raise ValueError('Missing reopened offset evidence for Section'+clock)
                    offsets[clock] = {'file':record['file'],'sha256':record['sha256'],
                                      'curves':values['curves'],'frame':values['frame']}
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
                if args.panel_selection:
                    frozen = state['flow']['input_snapshot']
                    for key in current:
                        if frozen[key] != current[key]:
                            raise ValueError('Selection changed during execution: ' + key)
                input_bindings.verify(state['flow']['input_snapshot'])
                save(folder/'verified.json',{'technical_only':True,'task_id':snapshot['task_id'],
                                             'retained':retained,'revision':state['revision'],
                                             'section_evidence':sections,'reopened_offsets':offsets,
                                             'rim_bridge_evidence':bridge_evidence,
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
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--oracle',type=Path,help='Known transformation control only')
    inputs.add_argument('--panel-selection',action='store_true',help='Choose geometry in empty plug-in dialogs')
    parser.add_argument('--auto-confirm-technical',required=True,action='store_true')
    args = parser.parse_args()
    with _service_instance():
        run(args)
