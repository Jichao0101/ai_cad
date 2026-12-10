"""单步CAD执行边界：只负责构造和测量，不修改运行状态、确认或重试预算。

调用者传入已解析参数和阶段资产；返回实际输出路径和测量值。
同一调用拥有其COM引用，不能将这些对象传到其他线程。
"""
import hashlib, json, math, shutil
from contextlib import ExitStack, contextmanager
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


@contextmanager
def _owned_document(doc, expected_path=None):
    """释放本次拥有的文档；失败时保留主错误及独立的关闭结果。"""
    identity = str(expected_path) if expected_path is not None else 'new_document'
    if expected_path is not None:
        try:
            if Path(doc.FullName).resolve() != Path(expected_path).resolve():
                raise ValueError('CATIA returned a different open document')
        except BaseException as error:
            # 身份未核实的文档可能属于用户；既不修改，也不替用户关闭。
            error.cad_cleanup = [{'document': identity, 'status': 'ownership_unverified'}]
            raise
    primary = None
    try:
        yield doc
    except BaseException as error:
        primary = error
        raise
    finally:
        result = {'document': identity, 'status': 'closed'}
        try:
            doc.Close()
        except BaseException as cleanup_error:
            result.update(status='close_failed', error=str(cleanup_error))
            if primary is None:
                cleanup_error.cad_cleanup = [result]
                raise
            primary.add_note('CAD document cleanup failed: '+str(cleanup_error))
        finally:
            if primary is not None:
                primary.cad_cleanup = [*getattr(primary, 'cad_cleanup', []), result]


def execute(folder, step, parameters, inputs, path):
    """执行一个完整工序；失败向上抛出，由运行时记录失败状态。"""
    import win32com.client
    app = None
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
                    original = app.Documents.NewFrom(filename)
                    owned.enter_context(_owned_document(original))
                    opened[filename] = original
                originals[role] = opened[filename]
            doc = app.Documents.Add('Part')
            owned.enter_context(_owned_document(doc))
            measured = design_inputs.create(originals, doc, selected, parameters['expected_families'])
            path = path.with_suffix('.CATPart')
            doc.SaveAs(str(path.resolve()))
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
            rim_guides.validate(parameters)
        elif step['operation']=='section_offset':
            section_offset.validate(parameters)
        elif step['operation']=='section_profile':
            section_profile.validate(parameters)
        elif step['operation']=='section_sources':
            section_sources.validate(parameters)
        elif step['operation']=='section_pair_offsets':
            section_pair_offsets.validate(parameters)
        elif step['operation']=='section_pair_profiles':
            section_pair_profiles.validate(parameters)
        elif step['operation'] in _RIM_OPERATIONS:
            if parameters:
                raise ValueError('Rim construction consumes upstream parameters only')
        else:
            native_datum.validate_reference_distance(parameters)
        path=path.with_suffix('.CATPart');shutil.copyfile(folder/source['file'],path)
        before_save_sha256=hashlib.sha256(path.read_bytes()).digest()
        doc=app.Documents.Open(str(path))
        with _owned_document(doc, path):
            if step['operation']=='native_symmetry':
                measured=native_symmetry.create(doc,pairs,column,parameters['positive_normal'])
            elif step['operation']=='native_datum':
                measured=native_datum.create(doc,parameters)
            elif step['operation']=='rim_guides':
                measured=rim_guides.create(doc,parameters)
            elif step['operation']=='section_offset':
                measured=section_offset.create(doc,parameters,path.with_suffix('.native'))
            elif step['operation']=='section_profile':
                measured=section_profile.build(doc,parameters)
            elif step['operation']=='section_sources':
                measured=section_sources.create(doc,parameters)
            elif step['operation']=='section_pair_offsets':
                measured=section_pair_offsets.create(doc,parameters,path.with_suffix('.native'))
            elif step['operation']=='section_pair_profiles':
                measured=section_pair_profiles.create(doc,parameters['clock'],parameters['width_mm'])
            elif step['operation'] in _RIM_OPERATIONS:
                measured=_RIM_OPERATIONS[step['operation']].create(doc)
                if step['operation']=='rim_end_sections':
                    measured={'end_count':len(measured),'end_sections':measured}
            else:
                measured=native_datum.create_reference_distance(doc,parameters)
            doc.Save()
            # 本分支必定新增特征；Saved=True及Save返回均不能证明磁盘已更新。
            # 文件变化仅为必要条件，不替代各工序的保存重开几何验收。
            if hashlib.sha256(path.read_bytes()).digest()==before_save_sha256:
                raise RuntimeError('CAD save did not persist new features: output is unchanged from input')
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
        doc=app.Documents.Add('Part')
        path=path.with_suffix('.CATPart')
        with _owned_document(doc):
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
            doc.SaveAs(str(path))
    elif step['operation'] in {'reference_baffle_profile','reference_baffle_solid','reference_baffle_assembly'}:
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart');shutil.copyfile(folder/inputs['source']['file'],path)
        before_save_sha256=hashlib.sha256(path.read_bytes()).digest()
        doc=app.Documents.Open(str(path))
        with _owned_document(doc, path):
            doc.Activate()
            part=doc.Part
            if step['operation']=='reference_baffle_profile':
                sketch=reference_baffle.create_profile(doc,parameters)
                measured=reference_baffle.measure_profile(doc,sketch,parameters)
            else:
                if step['operation']=='reference_baffle_solid':
                    sketch=part.HybridBodies.Item('工作界面').HybridBodies.Item('2.辐板结构创建').HybridSketches.Item('辐板草绘面')
                    body=reference_baffle.create_solid(doc,sketch,parameters)
                else:
                    reference_baffle.assemble_and_mirror(doc,part.Bodies.Item('辐板'),parameters['upstream_bindings'])
                    publications.prepare_display(doc)
                    body=part.MainBody
                measurable=doc.GetWorkbench('SPAWorkbench').GetMeasurable(part.CreateReferenceFromObject(body))
                measured={'volume_mm3':measurable.Volume*1e9,'area_mm2':measurable.Area*1e6,
                          'up_to_date':int(part.IsUpToDate(body))}
                if step['operation']=='reference_baffle_solid':
                    # CATIA可能将不可用的创建角度替换为默认5°且仍报告更新成功。
                    requested=[parameters['draft_angle_deg'],parameters['draft_second_angle_deg']]
                    actual=[body.Shapes.Item(name).DraftDomains.Item(1).DraftAngle.Value
                            for name in ['辐板拔模','辐板拔模第二侧']]
                    measured.update(draft_angle_deg=actual[0],draft_second_angle_deg=actual[1],
                                    draft_parameter_mismatches=sum(not math.isclose(a,b,rel_tol=0,abs_tol=1e-9)
                                                                   for a,b in zip(actual,requested)))
                    try:
                        measured['q06_measurement'] = reference_baffle.measure_thickness(doc, body, parameters)
                    except Exception as error:
                        # 工程测量失败必须可见，但不伪造几何失败或丢弃已构建实体。
                        measured['q06_measurement'] = {'status': 'not_executed',
                            'reason': type(error).__name__+': '+str(error), 'technical_consistency': None}
            doc.Save()
            if hashlib.sha256(path.read_bytes()).digest()==before_save_sha256:
                raise RuntimeError('CAD save did not persist new features: output is unchanged from input')
    elif step['operation'] in {'reference_spoke_locators','reference_spoke_bridges','reference_spoke_assembly'}:
        if step['operation']=='reference_spoke_locators':
            reference_spoke.validate_locator_parameters(parameters)
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart');shutil.copyfile(folder/inputs['source']['file'],path)
        before_save_sha256=hashlib.sha256(path.read_bytes()).digest()
        doc=app.Documents.Open(str(path))
        with _owned_document(doc, path):
            doc.Activate();part=doc.Part
            if step['operation']=='reference_spoke_locators':
                reference_spoke.validate_locator_inputs(doc,parameters)
                reference_spoke.update_baffle_width(doc,parameters['baffle_width_mm'])
                reference_spoke.create_middle_blank(doc,parameters['middle'])
                reference_spoke.create_middle_cut(doc,parameters['middle']['boundary'])
                reference_spoke.create_middle_draft(doc,parameters['middle'])
                reference_spoke.create_baffle_blank(doc,parameters['baffle'])
                reference_spoke.create_baffle_cut(doc,parameters['baffle']['boundary_sources'])
                reference_spoke.create_baffle_draft(doc,parameters['baffle'])
                reference_spoke.create_rim_blank(doc,parameters['rim'])
                reference_spoke.create_rim_cut(doc,parameters['rim']['boundary'])
                reference_spoke.create_rim_draft(doc,parameters['rim']['draft'])
                bodies=[part.Bodies.Item(name) for name in ['辐条中间段','辐条辐板段','辐条轮圈段']]
            elif step['operation']=='reference_spoke_bridges':
                bodies=[]
                for group in parameters['groups']:
                    reference_spoke_bridges.create_splines(doc,group)
                    reference_spoke_bridges.create_fills(doc,group)
                    bodies.append(reference_spoke_bridges.close_bridge(doc,group))
            else:
                reference_spoke.assemble_spokes(doc)
                publications.prepare_display(doc)
                bodies=[part.MainBody]
            part.Update()
            spa=doc.GetWorkbench('SPAWorkbench')
            measured={'up_to_date':int(all(part.IsUpToDate(body) for body in bodies))}
            if step['operation']=='reference_spoke_locators':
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
            doc.Save()
            if hashlib.sha256(path.read_bytes()).digest()==before_save_sha256:
                raise RuntimeError('CAD save did not persist new features: output is unchanged from input')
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
        path=path.with_suffix('.json')
        path.write_text(json.dumps({'measurements':measured,'inputs':inputs},ensure_ascii=False,indent=2),encoding='utf-8')
    elif step['operation']=='surface_spoke':
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart');shutil.copyfile(folder/inputs['source']['file'],path)
        doc=app.Documents.Open(str(path))
        with _owned_document(doc, path):
            measured=surface_spoke.create(doc,parameters)
            doc.Save()
    elif step['operation']=='edge_fillet':
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart');shutil.copyfile(folder/inputs['source']['file'],path)
        doc=app.Documents.Open(str(path))
        with _owned_document(doc, path):
            measured=edge_fillet.create(doc,parameters)
            doc.Save()
    elif step['operation']=='place':
        if app is None:app=cad_session.connect()
        if 'basis' in inputs and 'target_frame' in parameters:raise ValueError('Choose basis or explicit target frame, not both')
        target=read(folder/inputs['basis']['file']) if 'basis' in inputs else parameters['target_frame']
        path=path.with_suffix('.CATPart');shutil.copyfile(folder/inputs['source']['file'],path)
        doc=app.Documents.Open(str(path))
        with _owned_document(doc, path):
            measured=placement.create(doc,parameters['source_frame'],target,parameters.get('clocking_deg'))
            doc.Save()
    elif step['operation']=='publish_references':
        if not isinstance(parameters.get('prepare_display',False),bool):
            raise ValueError('prepare_display must be a boolean')
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart');shutil.copyfile(folder/inputs['source']['file'],path)
        doc=app.Documents.Open(str(path))
        with _owned_document(doc, path):
            measured=publications.create(doc,parameters['publications'])
            if parameters.get('prepare_display',False):
                measured['display']=publications.prepare_display(doc)
            doc.Save()
    elif step['operation']=='surface_guide':
        if app is None:app=cad_session.connect()
        source=inputs['source'];binding=source['input_manifest']['objects'][parameters['surface_binding']]
        path=path.with_suffix('.CATPart');shutil.copyfile(folder/source['file'],path)
        doc=app.Documents.Open(str(path))
        with _owned_document(doc, path):
            measured=surface_guide.create(doc,binding,read(folder/inputs['basis']['file']),parameters['plane_offset_mm'],parameters.get('start_hint_mm'))
            doc.Save()
    elif step['operation']=='native_guide':
        if app is None:app=cad_session.connect()
        if ('guide_binding' in parameters)==('guide_path' in parameters):
            raise ValueError('Choose exactly one guide binding or generated object path')
        source=inputs['source']
        binding=parameters['guide_path'] if 'guide_path' in parameters else source['input_manifest']['objects'][parameters['guide_binding']]
        path=path.with_suffix('.CATPart');shutil.copyfile(folder/source['file'],path)
        doc=app.Documents.Open(str(path))
        with _owned_document(doc, path):
            measured=native_guide.create(doc,binding,parameters.get('section_radius_mm'),parameters.get('start_fraction',0),parameters.get('end_fraction',1),parameters.get('rectangle'))
            doc.Save()
    elif step['operation']=='mirror':
        if app is None:app=cad_session.connect()
        path=path.with_suffix('.CATPart')
        shutil.copyfile(folder/inputs['source']['file'],path)
        doc=app.Documents.Open(str(path))
        with _owned_document(doc, path):
            measured=mirror.create(doc,read(folder/inputs['basis']['file']))
            doc.Save()
    elif step['operation'] in {'combine','subtract'}:
        if app is None:app=cad_session.connect()
        doc=app.Documents.Add('Part')
        path=path.with_suffix('.CATPart')
        with _owned_document(doc):
            roles=['stock','tool'] if step['operation']=='subtract' else list(inputs)
            if step['operation']=='combine' and 'basis' in inputs:
                datum.create(doc,read(folder/inputs['basis']['file']))
                roles.remove('basis')
            if step['operation']=='subtract' and set(inputs)!={'stock','tool'}:
                raise ValueError('Subtract requires exactly stock and tool inputs')
            measured=combine.create(app,doc,[(role,folder/inputs[role]['file']) for role in roles],
                                    mode='subtract' if step['operation']=='subtract' else 'union')
            doc.SaveAs(str(path))
    else:raise ValueError('Operation not implemented: '+step['operation'])
    return path, measured


def present(path):
    """打开已保存的本次产物供审阅，读回实际几何；不保存或修改零件。"""
    app = cad_session.connect()
    path = Path(path).resolve()
    doc = app.Documents.Open(str(path))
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
