"""单步CAD执行边界：只负责构造和测量，不修改运行状态、确认或重试预算。

调用者传入已解析参数和阶段资产；返回实际输出路径和测量值。
同一调用拥有其COM引用，不能将这些对象传到其他线程。
"""
import hashlib, json, math, shutil
from contextlib import ExitStack
from .cad_documents import acquire_document, save_document, declare_stage_scope
from pathlib import Path
from ai_cad import cad_session
from . import datum,baffle,flow,rim_segment,rim_bridge,spline_segment,combine,spoke,mirror,clearance,column_axis,plane_surface,surface_projection,circular_profile,symmetry_points,native_guide,publications,placement,checks,inputs as input_assets
from . import solid_domains
from . import edge_fillet
from . import surface_guide
from . import coverage
from . import surface_spoke
from . import reference_baffle
from . import reference_spoke, reference_spoke_bridges
from . import native_symmetry, native_datum, design_inputs, rim_guides, section_offset, section_profile, section_sources, section_pair_offsets, section_pair_profiles

from . import reference_rim, rim_end_sections, reference_rim_bridges, rim_finish

_RIM_OPERATIONS = {'reference_rim': reference_rim, 'rim_end_sections': rim_end_sections,
                   'reference_rim_bridges': reference_rim_bridges, 'rim_finish': rim_finish}


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))



def _body_metrics(doc, body):
    part = doc.Part
    measurable=doc.GetWorkbench('SPAWorkbench').GetMeasurable(part.CreateReferenceFromObject(body))
    return {'volume_mm3':measurable.Volume*1e9,'area_mm2':measurable.Area*1e6,
              'up_to_date':int(part.IsUpToDate(body))}


def _copy_part(folder, source, path):
    """核对实际将要打开的工作副本，防止预检后源文件发生变化。"""
    shutil.copyfile(folder/source['file'], path)
    copied = hashlib.sha256(path.read_bytes()).digest()
    if copied.hex() != source['sha256']:
        raise ValueError(f"工作副本与本次运行记录不符（{source['file']}）")
    return copied


def execute(folder, step, parameters, inputs, path):
    """执行一个完整工序；失败向上抛出，由运行时记录失败状态。"""
    # 此契约要求所有文档经acquire_document取得、保存经save_document执行。
    # 新增操作若修改宿主全局状态，须先扩展效果契约，不能沿用此声明。
    declare_stage_scope(folder, path, inputs)
    import win32com.client
    app = None
    op = step['operation']
    basis02 = parameters.get('mirror_basis') if op in (
        'rim_finish','reference_baffle_assembly','reference_spoke_assembly') else None
    if basis02 is not None:
        parameters = dict(parameters)
        parameters.pop('mirror_basis')
    if step['operation']=='datum':
        if 'column' in inputs:
            if 'column_point' in parameters or 'column_direction' in parameters:raise ValueError('Choose CAD column input or explicit column coordinates, not both')
            column=read(folder/inputs['column']['file'])
            parameters={**parameters,'column_point':column['point_mm'],'column_direction':column['direction']}
        planes={}
        for role in ['bottom','symmetry']:
            if role in inputs:
                if role+'_point' in parameters or role+'_normal' in parameters:raise ValueError('Choose CAD '+role+' plane or explicit coordinates, not both')
                planes[role]=read(folder/inputs[role]['file'])
                parameters={**parameters,role+'_point':planes[role]['point_mm'],role+'_normal':planes[role]['normal']}
        if 'bottom_surface' in inputs:
            if 'bottom' in inputs or 'bottom_point' in parameters or 'bottom_normal' in parameters:
                raise ValueError('Choose native bottom surface or planar bottom input, not both')
            if app is None:app=cad_session.connect()
            source=inputs['bottom_surface'];binding=source['input_manifest']['objects'][parameters['bottom_surface_binding']]
            seed,_,direction=datum.projection_seed(parameters)
            projection=surface_projection.project(app,folder/source['file'],binding,seed,direction,parameters['projection_extent_mm'])
            result=datum.solve(parameters,projection['origin_mm'])
            result['surface_projection']={**projection,'source_sha256':source['sha256']}
        else:result=datum.solve(parameters)
        if 'bottom' in planes:
            if app is None:app=cad_session.connect()
            plane=planes['bottom']
            distance=plane_surface.point_distance(app,folder/plane['source_file'],plane['scope'],result['origin_mm'])
            if not math.isfinite(distance) or distance>1e-6:raise ValueError('Projected origin lies outside the bound bottom surface')
            result['bottom_projection_distance_mm']=distance
        path=path.with_suffix('.json')
        path.write_text(json.dumps(result,indent=2),encoding='utf-8')
        measured={}
    elif step['operation']=='circular_profile':
        if app is None:app=cad_session.connect()
        source=inputs['source'];object_path=source['input_manifest']['objects'][parameters['surface_binding']]
        result=circular_profile.extract(app,folder/source['file'],object_path,read(folder/inputs['basis']['file']),parameters['radial_inset_mm'],parameters.get('plane_offset_mm',0))
        result['source_sha256']=source['sha256']
        path=path.with_suffix('.json');path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        measured={k:result[k] for k in ['radius_mm','source_radius_mm','radial_inset_mm']}
    elif step['operation']=='design_inputs':
        if app is None:app=cad_session.connect()
        if set(parameters)!={'bindings','expected_families'}:raise ValueError('Design input step requires bindings and expected_families')
        selected = {}
        for name, binding in parameters['bindings'].items():
            source = inputs[binding['source']]
            selected[name] = {'source': binding['source'],
                              'object_path': source['input_manifest']['objects'][binding['binding']]}
        # 文件打开成功后立即登记关闭；后续打开或导入失败也释放本次拥有的文档。
        with ExitStack() as owned:
            originals = {}
            opened = {}
            for role in dict.fromkeys(binding['source'] for binding in selected.values()):
                filename = str((folder/inputs[role]['file']).resolve())
                if filename not in opened:
                    # 仅从已固定输入读取几何，临时文档不保存，用户原件可保持打开。
                    original = owned.enter_context(acquire_document(app, 'NewFrom', filename))
                    opened[filename] = original
                originals[role] = opened[filename]
            doc = owned.enter_context(acquire_document(app, 'Add'))
            measured = design_inputs.create(originals, doc, selected, parameters['expected_families'])
            path = path.with_suffix('.CATPart')
            save_document(doc, path, save_as=True)
    elif step['operation'] in {'native_symmetry','native_datum','native_reference_distance','rim_guides','section_offset','section_profile','section_sources','section_pair_offsets','section_pair_profiles', *_RIM_OPERATIONS}:
        if app is None:app=cad_session.connect()
        source=inputs['source']
        if step['operation']=='native_symmetry':
            bindings=parameters['object_paths'] if 'object_paths' in parameters else source['input_manifest']['objects']
            pairs=[[bindings[name] for name in pair] for pair in parameters['point_pairs']]
            column=bindings[parameters['column_binding']]
        elif step['operation']=='native_datum':
            native_datum.validate(parameters)
        elif step['operation']=='rim_guides':
            from copy import deepcopy
            parameters = deepcopy(parameters)
            station_plan = parameters.pop('station_plan',None)
            crossing_plan = parameters.pop('crossing_plan',None)
            rim_guides.validate(parameters,solve_crossing=crossing_plan is not None)
        elif step['operation']=='section_offset':
            parameters = dict(parameters)
            observe_placement = parameters.pop('observe_placement',False)
            section_offset.validate(parameters)
        elif step['operation']=='section_profile':
            section_profile.validate(parameters)
        elif step['operation']=='section_sources':
            parameters = dict(parameters)
            observation = parameters.pop('section_observation',None)
            section_sources.validate(parameters)
        elif step['operation']=='section_pair_offsets':
            parameters = dict(parameters)
            direction_target = parameters.pop('direction_target',None)
            sign_options = {}
            section_pair_offsets.validate(parameters)
            section_record = source if parameters['clock']=='12' else inputs['section_sources']
            expected_curves = section_sources.source_snapshot(section_record)
            if section_record is not source and hashlib.sha256(
                    (folder/section_record['file']).read_bytes()).hexdigest() != section_record['sha256']:
                raise ValueError('截交曲线来源文件与本次运行记录不符')
        elif step['operation']=='section_pair_profiles':
            section_pair_profiles.validate(parameters)
        elif step['operation'] in _RIM_OPERATIONS:
            if parameters:
                raise ValueError('Rim construction consumes upstream parameters only')
        else:
            native_datum.validate_reference_distance(parameters)
        path=path.with_suffix('.CATPart')
        before_save_sha256=_copy_part(folder, source, path)
        if step['operation']=='section_pair_offsets' and direction_target is not None:
            # 只在阶段副本上试算一次。未保存且正常关闭，复核磁盘后重新打开建立正式偏置。
            with acquire_document(app,'Open',path) as trial:
                candidate = section_pair_offsets.create(trial,parameters,path.with_suffix('.native')/'trial',
                                                        expected_curves,signs=[-1]*5)
                observed = section_pair_offsets.center_sides(trial,candidate,direction_target,verify=False)
                total = candidate['q04_measurement']['configuration']['total_mm']
                sign_options['signs'] = section_pair_offsets.choose_signs(observed,total)
            if hashlib.sha256(path.read_bytes()).digest()!=before_save_sha256:
                raise ValueError('偏置试算已改变阶段文件，停止重建')
        with acquire_document(app, 'Open', path) as doc:
            if step['operation']=='native_symmetry':
                measured=native_symmetry.create(doc,pairs,column,parameters['positive_normal'])
            elif step['operation']=='native_datum':
                measured=native_datum.create(doc,parameters)
            elif step['operation']=='rim_guides':
                measured=rim_guides.create(doc,parameters,crossing_plan=crossing_plan,station_plan=station_plan)
            elif step['operation']=='section_offset':
                measured=section_offset.create(doc,parameters,path.with_suffix('.native'))
            elif step['operation']=='section_profile':
                measured=section_profile.build(doc,parameters)
            elif step['operation']=='section_sources':
                measured=section_sources.create(doc,parameters,observation=observation)
            elif step['operation']=='section_pair_offsets':
                measured=section_pair_offsets.create(doc,parameters,path.with_suffix('.native'),expected_curves,**sign_options)
                if direction_target is not None:
                    section_pair_offsets.center_sides(doc,measured,direction_target,verify=True)
            elif step['operation']=='section_pair_profiles':
                measured=section_pair_profiles.create(doc,parameters['clock'],parameters['width_mm'],
                    parameters.get('center_uv_mm'),parameters.get('reference_endpoint',0))
            elif step['operation']=='reference_rim':
                measured=reference_rim.create(doc,inputs)
            elif step['operation']=='reference_rim_bridges':
                if not source['measurements'].get('reopened_verified'):
                    raise ValueError('桥接需要本运行已重开核对的端面')
                measured=reference_rim_bridges.create(doc,source['measurements']['end_sections'])
            elif step['operation'] in _RIM_OPERATIONS:
                if basis02:
                    native_symmetry.verify_mirror(doc,basis02,op)
                measured=_RIM_OPERATIONS[step['operation']].create(doc)
            else:
                measured=native_datum.create_reference_distance(doc,parameters)
            if step['operation'] in ('section_profile','section_pair_profiles') and not math.isclose(
                    measured['width_mm'], parameters['width_mm'], rel_tol=0, abs_tol=1e-7):
                raise ValueError('截面宽度读回与本次请求不符：'+step['id'])
            save_document(doc, path, previous_sha256=before_save_sha256)
        if op=='native_symmetry':
            with acquire_document(app,'Open',path) as reopened:
                actual = native_symmetry.measure(reopened,parameters['positive_normal'])
                check = native_symmetry.verify_basis(measured,actual,actual['point_mm'],actual['normal'])
                measured = dict(actual,reopened_verified=True,symmetry_check=check)
        elif step['operation'] in clearance.RIM_STAGES:
            with acquire_document(app,'Open',path) as reopened:
                actual = _RIM_OPERATIONS[step['operation']].measure(reopened)
                if basis02:
                    actual['symmetry_check']=native_symmetry.verify_mirror(reopened,basis02,op)
                for key in ('volume_mm3','area_mm2'):
                    if not math.isclose(measured[key],actual[key],rel_tol=1e-6,abs_tol=1e-5):
                        raise ValueError('轮圈重开前后实体测量不一致：'+key)
                measured = {**measured,**actual,'reopened_verified':True,
                            'rim_clearance':clearance.rim_clearance(reopened,step['operation'],actual['volume_mm3'])}
        elif step['operation'] in ('native_reference_distance','native_datum'):
            reader = (native_datum.measure_reference_distance if step['operation']=='native_reference_distance'
                      else native_datum.measure)
            with acquire_document(app, 'Open', path) as reopened:
                readback = reader(reopened,parameters)
                native_datum.verify_reopened(step['operation'],measured,readback,parameters)
                measured = {**readback,'reopened_verified':True}
                if step['operation']=='native_datum' and step['id']=='origin':
                    measured['middle_height'] = native_datum.observe_middle_height(reopened, parameters, readback)
        elif step['operation']=='rim_guides':
            with acquire_document(app, 'Open', path) as reopened:
                readback = rim_guides.measure(reopened, parameters)
                rim_guides.verify_reopened(measured, readback)
                if station_plan:
                    stations = rim_guides.read_stations(reopened,station_plan,readback)
                    for name,station in stations.items():
                        before = measured['stations'][name]
                        if (abs(station['station_ratio']-before['station_ratio']) > 1e-9
                                or math.dist(station['point_mm'],before['point_mm']) > 1e-5):
                            raise ValueError(name+' 重开后引导站位发生变化')
                    readback['stations'] = stations
                if crossing_plan or any(r['measurement']=='twelve_crossing_mm' for r in step.get('checks',[])):
                    from .design_parameters import crossing_measurements
                    readback.update(crossing_measurements(source['measurements'],readback['guides'],parameters))
                if crossing_plan:
                    solutions=measured['extension_solutions']
                    if set(solutions) != {'six','twelve'}:
                        raise ValueError('外推求解缺少 6 点或 12 点结果')
                    for name, solution in solutions.items():
                        if not readback[name+'_retained_mm'] > 1e-5:
                            raise ValueError(name+' 重开后保留端未处于9点侧')
                        signed=readback[name+'_crossing_mm']
                        if solution.get('automatic') and not signed > .001:
                            raise ValueError(name+' 重开后越界量未超过建模容差')
                        if abs(signed-solution.get('end_mm',solution['start_mm']))>.001:
                            raise ValueError(name+' 裁剪后跨面端点与外推求解不一致')
                    readback['extension_solutions']=solutions
                measured = {**readback, 'reopened_verified': True, 'edge_preflight':measured['edge_preflight']}
        elif step['operation']=='section_sources':
            with acquire_document(app,'Open',path) as reopened:
                after = section_sources.measure(reopened)
                section_sources.verify_directed_curves(measured['curves'],after['curves'])
                if observation is not None:
                    endpoints = section_sources.placement_binding(after['curves'],observation)
                    if endpoints!=measured['extreme_endpoints']:
                        raise ValueError('重开后截线参考端点身份发生变化')
                    after.update(extreme_endpoints=endpoints,reversed_roles=measured['reversed_roles'])
                measured = dict(after,reopened_verified=True)
        elif step['operation']=='section_offset':
            with acquire_document(app,'Open',path) as reopened:
                measured=section_offset.read_reopened(reopened,parameters['offset_mm'],measured)
                if observe_placement:
                    from .section_placement import observe
                    measured['placement'] = observe(reopened,parameters['surface_path'],measured['axis_data'])
        elif step['operation'] in ('section_profile','section_pair_profiles'):
            with acquire_document(app,'Open',path) as reopened:
                after = (section_profile.measure(reopened) if step['operation']=='section_profile'
                         else section_pair_profiles.measure(reopened,parameters['clock']))
                section_profile.verify_reopened(measured,after,parameters['width_mm'])
                if 'reference_endpoint' in parameters:
                    points = source['measurements']['source_readback']['Section12Source2']['samples_mm']
                    expected = points[-3:] if parameters['reference_endpoint'] else points[:3]
                    if not all(math.dist(row['reference_endpoint_mm'],expected)<=1e-5 for row in (measured,after)):
                        raise ValueError('12 点测量参考点未落在本件选定端点')
                if 'center_uv_mm' in parameters:
                    if not all(math.dist(row['center_uv_mm'],parameters['center_uv_mm'])<1e-5
                               for row in (measured,after)):
                        raise ValueError('重开前后定位线与本件推导中心不符')
                if step['operation']=='section_pair_profiles':
                    clock = parameters['clock']
                    key = {'12':'q04_profile_measurement','6':'q05_profile_measurement'}[clock]
                    if key in after:
                        after[key]['local_sides'] = section_pair_profiles.observe_offset_sides(
                            reopened, clock, after, source['measurements']['curves'])
                measured=dict(after,reopened_verified=True,offset_source_sha256=source['sha256'])
        elif step['operation']=='rim_end_sections':
            with acquire_document(app, 'Open', path) as reopened:
                readback = rim_end_sections.measure(reopened)
                rim_end_sections.verify_reopened(measured, readback)
                measured = {'end_count': len(readback), 'end_sections': readback,
                            'reopened_verified': True}
        elif step['operation']=='section_pair_offsets':
            with acquire_document(app, 'Open', path) as reopened:
                measured = section_pair_offsets.read_reopened(
                    reopened, parameters, path.with_suffix('.native')/'reopened', expected_curves, measured, **sign_options)
                if direction_target is not None:
                    actual = section_pair_offsets.center_sides(reopened,measured,direction_target,verify=True)
                    measured['q04_measurement']['direction_search'] = dict(
                        target=direction_target,trial_signs=[-1]*5,trial=observed,
                        selected_signs=sign_options['signs'],reopened=actual)
                measured['section_sources_sha256'] = section_record['sha256']
    elif step['operation']=='symmetry_points':
        if app is None:app=cad_session.connect()
        source=inputs['source'];bindings=source['input_manifest']['objects']
        pairs=[[bindings[name] for name in pair] for pair in parameters['point_pairs']]
        result=symmetry_points.extract(app,folder/source['file'],pairs,parameters['positive_normal'])
        result['source_sha256']=source['sha256']
        path=path.with_suffix('.json');path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        measured={'maximum_pair_deviation_mm':result['maximum_pair_deviation_mm']}
    elif step['operation']=='plane_surface':
        if app is None:app=cad_session.connect()
        source=inputs['source'];object_path=source['input_manifest']['objects'][parameters['surface_binding']]
        result=plane_surface.extract(app,folder/source['file'],object_path,parameters['positive_normal'])
        result.update(source_file=source['file'],source_sha256=source['sha256'])
        path=path.with_suffix('.json');path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        measured={}
    elif step['operation']=='column_axis':
        if app is None:app=cad_session.connect()
        source=inputs['source']
        object_path=source['input_manifest']['objects'][parameters['scope_binding']]
        result=column_axis.extract(app,folder/source['file'],object_path,parameters['positive_direction'])
        result['source_sha256']=source['sha256']
        path=path.with_suffix('.json');path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        measured={'radius_mm':result['radius_mm']}
    elif step['operation'] in {'baffle','rim_segment','rim_bridge','spline_segment','spoke','surface_spoke_demo'}:
        if app is None:app=cad_session.connect()
        basis=read(folder/inputs['basis']['file'])
        if step['operation']=='rim_bridge' and 'endpoints' in parameters:
            if set(parameters)-{'endpoints','tangent_ends'}:
                raise ValueError('Choose upstream endpoint bindings or explicit bridge sections, not both')
            parameters={**rim_bridge.from_endpoints(basis,{key:value for key,value in inputs.items() if key!='basis'},parameters['endpoints']),
                        'tangent_ends':parameters.get('tangent_ends',False)}
        path=path.with_suffix('.CATPart')
        with acquire_document(app, 'Add') as doc:
            datum.create(doc,basis)
            if step['operation']=='baffle':
                if 'profile' in inputs:
                    if 'outline' in parameters or 'radius_mm' in parameters:raise ValueError('Choose measured profile input or explicit outline/radius, not both')
                    profile=read(folder/inputs['profile']['file'])
                    baffle.create(doc,None,profile['sketch_frame'],parameters['thickness_mm'],profile['radius_mm'])
                else:baffle.create(doc,parameters.get('outline'),basis['sketch_frame'],parameters['thickness_mm'],parameters.get('radius_mm'))
                measured=baffle.measure(doc)
            elif step['operation']=='rim_segment':
                measured=rim_segment.create(doc,basis,parameters)
            elif step['operation']=='spline_segment':
                measured=spline_segment.create(doc,basis,parameters)
            elif step['operation']=='rim_bridge':
                measured=rim_bridge.create(doc,basis,parameters)
            elif step['operation']=='surface_spoke_demo':
                measured=surface_spoke.create_demo(doc,basis,parameters)
            else:
                measured=spoke.create(doc,basis,parameters)
            save_document(doc, path, save_as=True)
    elif step['operation'] in {'reference_baffle_profile','reference_baffle_solid','reference_baffle_assembly'}:
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart')
        before_save_sha256=_copy_part(folder, inputs['source'], path)
        with acquire_document(app, 'Open', path) as doc:
            doc.Activate()
            part=doc.Part
            if step['operation']=='reference_baffle_profile':
                sketch=reference_baffle.create_profile(doc,parameters)
                from . import sketch_roles
                measured=reference_baffle.measure_profile(doc,sketch,parameters)
                measured['sketch_roles'] = sketch_roles.read_profile(
                    sketch, parameters['top_mm'], parameters['bottom_mm'])
            else:
                if step['operation']=='reference_baffle_solid':
                    sketch = input_assets.resolve_object(part, [
                        {'collection':'HybridBodies','name':'工作界面'},
                        {'collection':'HybridBodies','name':'2.辐板结构创建'},
                        {'collection':'HybridSketches','name':'辐板草绘面'}])
                    vertex_delta = reference_baffle.verify_profile_input(
                        inputs['source']['measurements'], reference_baffle.measure_profile(doc, sketch, parameters))
                    reference_baffle.create_solid(doc,sketch,parameters)
                else:
                    if basis02:
                        native_symmetry.verify_mirror(doc,basis02,op)
                    reference_baffle.assemble_and_mirror(doc,part.Bodies.Item('辐板'),parameters['upstream_bindings'])
                    publications.prepare_display(doc)
                    measured = _body_metrics(doc, part.MainBody)
            save_document(doc, path, previous_sha256=before_save_sha256)
        if step['operation']=='reference_baffle_solid':
            with acquire_document(app, 'Open', path) as doc:
                doc.Activate()
                body = input_assets.resolve_object(doc.Part, [{'collection':'Bodies','name':'辐板'}])
                measured = _body_metrics(doc, body)
                measured['profile_input_readback'] = {'sha256': inputs['source']['sha256'],
                                                       'max_vertex_delta_mm':vertex_delta}
                # CATIA可能将不可用的创建角度替换为默认5°且仍报告更新成功。
                requested=[parameters['draft_angle_deg'],parameters['draft_second_angle_deg']]
                actual=[body.Shapes.Item(name).DraftDomains.Item(1).DraftAngle.Value
                        for name in ['辐板拔模','辐板拔模第二侧']]
                measured.update(draft_angle_deg=actual[0],draft_second_angle_deg=actual[1],
                                draft_parameter_mismatches=sum(not math.isclose(a,b,rel_tol=0,abs_tol=1e-9)
                                                               for a,b in zip(actual,requested)))
                try:
                    measured.update(reference_baffle.measure_planes(doc, body, parameters))
                except Exception as error:
                    # 工程测量失败必须可见，但不伪造几何失败或丢弃已构建实体。
                    measured['q03_planar_observation'] = {'status': 'not_executed',
                        'reason': '辐板平面读取或端面识别失败，见厚度测量记录'}
                    measured['q06_measurement'] = {'status': 'not_executed',
                        'reason': type(error).__name__+': '+str(error), 'technical_consistency': None}
                measured['q06_measurement']['source'] = 'reopened_catpart'
    elif step['operation'] in {'reference_spoke_locators','reference_spoke_bridges','reference_spoke_assembly'}:
        if step['operation']=='reference_spoke_locators':
            reference_spoke.validate_locator_parameters(parameters)
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart')
        before_save_sha256=_copy_part(folder, inputs['source'], path)
        with acquire_document(app, 'Open', path) as doc:
            doc.Activate();part=doc.Part
            if step['operation']=='reference_spoke_locators':
                reference_spoke.validate_locator_inputs(doc,parameters)
                expected = parameters['baffle']['expected_thickness_mm']
                if not math.isclose(part.Parameters.Item('AiCad_BaffleThickness').Value, expected,
                                    rel_tol=0, abs_tol=1e-6):
                    raise ValueError('0078 上游辐板厚度与任务不符')
                change=inputs['source'].get('design_decision',{}).get('width_change')
                if change:
                    reference_spoke.update_baffle_width(doc,parameters['baffle_width_mm'],approved=change)
                else:
                    reference_spoke.update_baffle_width(doc,parameters['baffle_width_mm'])
                spans = reference_spoke.create_locators(doc,parameters)
                bodies=[part.Bodies.Item(name) for name in ['辐条中间段','辐条辐板段','辐条轮圈段']]
            elif step['operation']=='reference_spoke_bridges':
                bodies=[]
                for group in parameters['groups']:
                    reference_spoke_bridges.create_splines(doc,group)
                    reference_spoke_bridges.create_fills(doc,group)
                    bodies.append(reference_spoke_bridges.close_bridge(doc,group))
            else:
                if basis02:
                    native_symmetry.verify_mirror(doc,basis02,op)
                reference_spoke.assemble_spokes(doc)
                publications.prepare_display(doc)
                bodies=[part.MainBody]
            part.Update()
            spa=doc.GetWorkbench('SPAWorkbench')
            measured={'up_to_date':int(all(part.IsUpToDate(body) for body in bodies))}
            if step['operation']=='reference_spoke_locators':
                measured['technical_extents'] = spans
                measured.update(reference_spoke.measure_locator_drafts(doc, parameters))
            for i,body in enumerate(bodies,1):
                measurable=spa.GetMeasurable(part.CreateReferenceFromObject(body))
                measured['volume_'+str(i)+'_mm3']=measurable.Volume*1e9
                measured['area_'+str(i)+'_mm2']=measurable.Area*1e6
            if step['operation']=='reference_spoke_bridges':
                support=part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
                mismatches=0
                for group in parameters['groups']:
                    shapes=support.HybridBodies.Item(group['name']).HybridShapes
                    for definition in group['splines']:
                        spline=shapes.Item(definition['name'])
                        for index,point in enumerate(definition['points'],1):
                            actual=spline.GetPointConstraintFromCurve(index)[1]
                            mismatches+=not math.isclose(actual,point['tension'],rel_tol=0,abs_tol=1e-9)
                            if definition['name']=='样条线.1' and index==1:
                                measured['first_spline_start_tension']=actual
                measured['tension_parameter_mismatches']=mismatches
            save_document(doc, path, previous_sha256=before_save_sha256)
        if step['operation']=='reference_spoke_bridges':
            with acquire_document(app,'Open',path) as reopened:
                measured['reopened_join_mm'] = reference_spoke_bridges.read_joins(reopened, parameters['groups'])
        if step['operation']=='reference_spoke_locators':
            from . import middle_search
            search = None
            for attempt in range(2):
                with acquire_document(app,'Open',path) as reopened:
                    from . import spoke_extent, sketch_roles
                    measured['sketch_roles'] = sketch_roles.read_locators(reopened.Part, parameters)
                    measured['reopened_extents_mm'] = spoke_extent.verify_reopened(
                        reopened.Part, spans, search['selected'] if attempt else None, parameters['middle'])
                    measured['reopened_locator_walls_mm'] = reference_spoke.read_locator_walls(reopened, parameters)
                    measured['locator_height_mm'] = reference_spoke.locator_height(reopened.Part)
                    measured['middle_clearances'] = clearance.middle_clearances(app,reopened,folder,inputs,parameters)
                    if change:
                        sketch = reopened.Part.HybridBodies.Item('工作界面').HybridBodies.Item(
                            '2.辐板结构创建').HybridSketches.Item('辐板草绘面')
                        width = float(sketch.Constraints.Item('辐板宽度').Dimension.Value)
                        if not math.isclose(width,change['after_mm'],abs_tol=1e-6,rel_tol=0):
                            raise ValueError('辐板宽度重开读回与本次确认不一致')
                        measured['reopened_baffle_width_mm']=width
                        specification=inputs['source']['design_decision']['baffle_recheck']
                        try:
                            body=reference_spoke.generated_baffle_body(reopened)
                            observations=reference_baffle.measure_planes(reopened,body,specification)
                            observations['q06_measurement'].update(source='reopened_catpart',scope='post_width_change_baffle')
                            observations['q03_planar_observation']['scope']='post_width_change_planar_faces_only'
                            measured.update(observations)
                        except Exception as error:
                            measured['q06_measurement']={'status':'not_executed','technical_consistency':None,
                                'reason':'改宽后端面测量未完成：'+type(error).__name__}
                            measured['q03_planar_observation']={'status':'not_executed','reason':'改宽后平面读取未完成'}
                    if attempt:
                        middle_search.verify_position(reopened,search['selected'],parameters['middle'])
                        reference_spoke_bridges.verify_middle_supports(reopened,parameters['middle_supports'])
                        measured.update(reference_spoke.measure_locator_drafts(reopened,parameters))
                        spa = reopened.GetWorkbench('SPAWorkbench')
                        for i,name in enumerate(('辐条中间段','辐条辐板段','辐条轮圈段'),1):
                            body = reopened.Part.Bodies.Item(name)
                            if not reopened.Part.IsUpToDate(body):
                                raise ValueError('候选定位体未更新')
                            obj = spa.GetMeasurable(reopened.Part.CreateReferenceFromObject(body))
                            measured[f'volume_{i}_mm3']=obj.Volume*1e9
                            measured[f'area_{i}_mm2']=obj.Area*1e6
                targets = measured['middle_clearances']['targets']
                for label,field in [('A面','middle_a_gap_mm'),('开关包络','middle_switch_gap_mm')]:
                    measured[field]=targets[label].get('minimum_distance_mm')
                if attempt:
                    for label in ('A面','开关包络'):
                        if abs(targets[label]['minimum_distance_mm']-search['selected'][label])>1e-5:
                            raise ValueError('候选间距重开读回不一致')
                    actual = {k:v['minimum_distance_mm'] for k,v in targets.items()}
                    if not middle_search.meets_limits(actual,parameters['middle_limits_mm']):
                        raise ValueError('重开后的间距低于本次设计下限')
                    if 'volume_mm3' in search['selected']:
                        volume=measured['volume_1_mm3']
                        if not math.isclose(volume,search['selected']['volume_mm3'],rel_tol=1e-8,abs_tol=1e-5):
                            raise ValueError('中间段体积重开读回不一致')
                        search['reopened_volume_mm3']=volume
                    search.update(applied=True,status='applied',reopened_mm=actual)
                    break
                if not parameters.get('search_middle_position'):
                    break
                search = middle_search.evaluate(app,path,folder,inputs,parameters,measured['middle_clearances'])
                if 'wheel_limits_mm' in parameters:
                    from . import wheel_search
                    search=wheel_search.evaluate(app,path,folder,inputs,parameters,search)
                    measured['wheel_feasible']=int(search['status']=='eligible')
                    measured['wheel_preview_available']=int(search['status'] in ('eligible','preview'))
                measured['middle_search']=search
                if parameters.get('middle_limits_mm') and search['status']=='technical_error':
                    raise ValueError('中间段试算技术错误：'+search['reason'])
                if search['status'] not in ('eligible','preview'):
                    break
                search['baseline']=measured['middle_clearances']
                middle_search.apply_selected(app,path,search,parameters)
    elif step['operation']=='solid_domains':
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.stp')
        measured=solid_domains.measure(app,folder/inputs['source']['file'],path)
    elif step['operation']=='coverage':
        if app is None:app=cad_session.connect()
        measured=coverage.measure(app,folder/inputs['target']['file'],folder/inputs['required']['file'])
        path=path.with_suffix('.json')
        path.write_text(json.dumps({'measurements':measured,'inputs':inputs},ensure_ascii=False,indent=2),encoding='utf-8')
    elif step['operation']=='clearance':
        if app is None:app=cad_session.connect()
        object_paths=[inputs[role]['input_manifest']['objects'][parameters[role+'_binding']]
                      if role+'_binding' in parameters else None for role in ['first','second']]
        measured=clearance.measure(app,folder/inputs['first']['file'],folder/inputs['second']['file'],object_paths)
        if 'wheel_expected' in parameters:
            from . import wheel_search
            with acquire_document(app,'NewFrom',(folder/inputs['first']['file']).resolve()) as doc:
                with acquire_document(app,'NewFrom',(folder/inputs['second']['file']).resolve()) as other:
                    actual=wheel_search.measure(doc,other,parameters['face_path'],object_paths[1])
            wheel_search.verify(actual,parameters['wheel_expected'],parameters['wheel_limits_mm'],
                                contact_preview=parameters.get('contact_preview',False))
            measured['wheel_readback']=actual
        path=path.with_suffix('.json')
        path.write_text(json.dumps({'measurements':measured,'inputs':inputs},ensure_ascii=False,indent=2),encoding='utf-8')
    elif step['operation']=='surface_spoke':
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart')
        _copy_part(folder, inputs['source'], path)
        with acquire_document(app, 'Open', path) as doc:
            measured=surface_spoke.create(doc,parameters)
            save_document(doc, path)
    elif step['operation']=='edge_fillet':
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart')
        _copy_part(folder, inputs['source'], path)
        with acquire_document(app, 'Open', path) as doc:
            measured=edge_fillet.create(doc,parameters)
            save_document(doc, path)
    elif step['operation']=='place':
        if app is None:app=cad_session.connect()
        if 'basis' in inputs and 'target_frame' in parameters:raise ValueError('Choose basis or explicit target frame, not both')
        target=read(folder/inputs['basis']['file']) if 'basis' in inputs else parameters['target_frame']
        path=path.with_suffix('.CATPart')
        _copy_part(folder, inputs['source'], path)
        with acquire_document(app, 'Open', path) as doc:
            measured=placement.create(doc,parameters['source_frame'],target,parameters.get('clocking_deg'))
            save_document(doc, path)
    elif step['operation']=='publish_references':
        if not isinstance(parameters.get('prepare_display',False),bool):
            raise ValueError('prepare_display must be a boolean')
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart')
        _copy_part(folder, inputs['source'], path)
        with acquire_document(app, 'Open', path) as doc:
            measured=publications.create(doc,parameters['publications'])
            if parameters.get('prepare_display',False):
                measured['display']=publications.prepare_display(doc)
            save_document(doc, path)
    elif step['operation']=='surface_guide':
        if app is None:app=cad_session.connect()
        source=inputs['source'];binding=source['input_manifest']['objects'][parameters['surface_binding']]
        path=path.with_suffix('.CATPart')
        _copy_part(folder, source, path)
        with acquire_document(app, 'Open', path) as doc:
            measured=surface_guide.create(doc,binding,read(folder/inputs['basis']['file']),parameters['plane_offset_mm'],parameters.get('start_hint_mm'))
            save_document(doc, path)
    elif step['operation']=='native_guide':
        if app is None:app=cad_session.connect()
        if ('guide_binding' in parameters)==('guide_path' in parameters):
            raise ValueError('Choose exactly one guide binding or generated object path')
        source=inputs['source']
        binding=parameters['guide_path'] if 'guide_path' in parameters else source['input_manifest']['objects'][parameters['guide_binding']]
        path=path.with_suffix('.CATPart')
        _copy_part(folder, source, path)
        with acquire_document(app, 'Open', path) as doc:
            measured=native_guide.create(doc,binding,parameters.get('section_radius_mm'),parameters.get('start_fraction',0),parameters.get('end_fraction',1),parameters.get('rectangle'))
            save_document(doc, path)
    elif step['operation']=='mirror':
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart')
        _copy_part(folder, inputs['source'], path)
        with acquire_document(app, 'Open', path) as doc:
            measured=mirror.create(doc,read(folder/inputs['basis']['file']))
            save_document(doc, path)
    elif step['operation'] in {'combine','subtract'}:
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart')
        with acquire_document(app, 'Add') as doc:
            roles=['stock','tool'] if step['operation']=='subtract' else list(inputs)
            if step['operation']=='combine' and 'basis' in inputs:
                datum.create(doc,read(folder/inputs['basis']['file']))
                roles.remove('basis')
            if step['operation']=='subtract' and set(inputs)!={'stock','tool'}:
                raise ValueError('Subtract requires exactly stock and tool inputs')
            measured=combine.create(app,doc,[(role,folder/inputs[role]['file']) for role in roles],
                                    mode='subtract' if step['operation']=='subtract' else 'union')
            save_document(doc, path, save_as=True)
    else:raise ValueError('Operation not implemented: '+step['operation'])
    if basis02 and op!='rim_finish':
        with acquire_document(app,'Open',path) as reopened:
            measured['symmetry_check']=native_symmetry.verify_mirror(reopened,basis02,'assembled')
    return path, measured


def present(path):
    """打开已保存的本次产物供审阅，读回实际几何；不保存或修改零件。"""
    app = cad_session.connect()
    path = Path(path).resolve()
    documents = app.Documents
    matches = []
    for index in range(1, documents.Count + 1):
        candidate = documents.Item(index)
        if str(candidate.Name).casefold() == path.name.casefold():
            if Path(candidate.FullName).resolve() != path:
                raise ValueError('当前会话已有同名的其他零件，请先核对文档。')
            matches.append(candidate)
    if len(matches) > 1:
        raise ValueError('当前会话有多个匹配文档。')
    doc = matches[0] if matches else documents.Open(str(path))
    if not doc.Saved:
        raise ValueError('目标文档存在未保存修改，请先核对当前零件。')
    if Path(doc.FullName).resolve() != path:
        raise ValueError("CATIA returned a different presentation document")
    doc.Activate()
    part = doc.Part
    body = part.MainBody
    result = {"file": str(path), "up_to_date": bool(part.IsUpToDate(body))}
    # 基准/引导阶段的PartBody为空，体积不适用；工序几何仍由各自检查核验。
    # 有实体特征时保留原测量及异常，不把测量失败伪装成零体积或通过。
    if body.Shapes.Count:
        measured = doc.GetWorkbench("SPAWorkbench").GetMeasurable(part.CreateReferenceFromObject(body))
        result.update(volume_mm3=measured.Volume * 1e9, area_mm2=measured.Area * 1e6)
    app.ActiveWindow.ActiveViewer.Reframe()
    return result
