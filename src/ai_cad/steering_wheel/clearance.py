"""同一设计全局坐标下两个阶段实体的CATIA最小距离测量。"""
import math
from contextlib import ExitStack
from .cad_documents import acquire_document
from .inputs import resolve_object


def closest_pair(distance, first, second):
    if (type(distance) not in (int, float) or not math.isfinite(distance) or distance < 0
            or any(not isinstance(p, (list,tuple)) or len(p) != 3 for p in (first,second))
            or any(type(v) not in (int,float) or not math.isfinite(v) for p in (first,second) for v in p)):
        raise ValueError('CATIA returned invalid clearance measurements')
    if abs(math.dist(first,second)-distance)>1e-5:
        raise ValueError('Closest points disagree with minimum distance')
    return {'first_point_mm':list(first),'second_point_mm':list(second)}


def switch_observation(measured):
    distance = measured.get('minimum_distance_mm')
    if type(distance) not in (int,float) or not math.isfinite(distance) or distance < 0:
        return None
    reason = '缺少业务阈值。'
    if distance == 0:
        reason += '零距离无法区分接触和穿透。'
    result = {'name':'骨架到开关包络的最小距离','actual_mm':distance,'status':'pending','reason':reason}
    try:
        result.update(closest_pair(distance,measured.get('first_point_mm'),measured.get('second_point_mm')))
    except ValueError:
        result['reason'] += '最近点坐标缺失或与距离不符，需复核。'
    return result


def measure(app,first_path,second_path,object_paths=(None,None)):
    documents=[]
    with ExitStack() as owned:
        # 测量不修改产物；独立临时文档避免当前展示件/输入件与磁盘副本的标识冲突。
        for path in (first_path,second_path):
            documents.append(owned.enter_context(acquire_document(app, 'NewFrom', path)))
        return measure_open(documents,object_paths)


def measure_open(documents, object_paths):
    import pythoncom,win32com.client
    references=[];objects=[]
    for doc,object_path in zip(documents,object_paths):
        if object_path is not None:
            feature=resolve_object(doc.Part,object_path)
            objects.append({'path':object_path,'feature':feature.Name})
        else:
            body=doc.Part.MainBody
            if body.Shapes.Count<1:raise ValueError('Clearance input has no solid feature; supply an explicit object binding for surface inputs')
            # 镜像等末特征可能只含增量半体；默认必须测量完整结果Body。
            feature=body
            objects.append({'body':body.Name,'feature':feature.Name,'scope':'whole_body'})
        references.append(doc.Part.CreateReferenceFromObject(feature))
    measurable=documents[0].GetWorkbench('SPAWorkbench').GetMeasurable(references[0])
    distance=float(measurable.GetMinimumDistance(references[1]))
    points=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*9)
    measurable._oleobj_.Invoke(measurable._oleobj_.GetIDsOfNames('GetMinimumDistancePoints'),0,1,0,references[1]._oleobj_,points)
    coordinates=list(points.value)[:6]
    pair = closest_pair(distance,coordinates[:3],coordinates[3:])
    return {'minimum_distance_mm':distance,**pair,
            'first_object':objects[0],'second_object':objects[1]}


RIM_STAGES = {
    'reference_rim':'三段扫掠后',
    'reference_rim_bridges':'两处桥接后',
    'rim_finish':'裁剪镜像后',
}


RIM_PARTS = {
    'reference_rim': ('Rim12','Rim9','Rim6'),
    'reference_rim_bridges': ('Rim12','Rim9','Rim6','Bridge12To9','Bridge9To6'),
    'rim_finish': ('RimXOZSplit','RimXOZMirror'),
}
RIM_LABELS = {'Rim12':'12 点扫掠段','Rim9':'9 点扫掠段','Rim6':'6 点扫掠段',
              'Bridge12To9':'12 至 9 点桥接','Bridge9To6':'9 至 6 点桥接',
              'RimXOZSplit':'裁剪保留半圈','RimXOZMirror':'镜像半圈'}


def verify_rim_parts(operation, total_volume, distance, parts):
    """核对增量特征是否与本阶段整体相符，避免把累计实体当作局部几何。"""
    if set(parts)!=set(RIM_PARTS[operation]):
        raise ValueError('轮圈分区缺失或与阶段不符')
    for item in parts.values():
        volume=item['volume_mm3']
        if not math.isfinite(volume) or volume<=0:
            raise ValueError('分区体积无效')
        closest_pair(item['minimum_distance_mm'],item['first_point_mm'],item['second_point_mm'])
    volume_sum=math.fsum(row['volume_mm3'] for row in parts.values())
    minimum=min(row['minimum_distance_mm'] for row in parts.values())
    if not math.isclose(volume_sum,total_volume,rel_tol=1e-6,abs_tol=1e-5):
        raise ValueError('分区体积和与整体不一致')
    if not abs(minimum-distance)<=.001:
        raise ValueError('分区最小距离与整体不一致')
    return dict(volume_error_mm3=volume_sum-total_volume,distance_error_mm=minimum-distance)


def rim_clearance(doc,operation,total_volume):
    """同一重开件中的完整轮圈 Body 和导入 A 面，避免只测末特征。"""
    from . import design_inputs, reference_rim
    body = [{'collection':'Bodies','name':reference_rim.BODY}]
    surface = [{'collection':'HybridBodies','name':design_inputs.CONTAINER},
               {'collection':'HybridShapes','name':'A面'}]
    try:
        data = measure_open((doc,doc),(body,surface))
    except Exception as error:
        return dict(status='not_executed',reason=type(error).__name__+': '+str(error))
    parts = {}
    try:
        spa=doc.GetWorkbench('SPAWorkbench')
        for name in RIM_PARTS[operation]:
            path=body+[{'collection':'Shapes','name':name}]
            feature=resolve_object(doc.Part,path)
            if not doc.Part.IsUpToDate(feature):
                raise ValueError(name+' 未更新')
            volume=spa.GetMeasurable(doc.Part.CreateReferenceFromObject(feature)).Volume*1e9
            parts[name]=dict(measure_open((doc,doc),(path,surface)),volume_mm3=volume)
        check=verify_rim_parts(operation,total_volume,data['minimum_distance_mm'],parts)
        partition=dict(status='measured',parts=parts,**check)
    except Exception as error:
        partition=dict(status='not_executed',reason=type(error).__name__+': '+str(error))
    return dict(status='measured',scope='whole_rim_body_to_input_surface',partition=partition,**data)


def rim_observations(step,record):
    """工序实测独立于截面和 DS 判定，记录不完整时不显示距离。"""
    if not record.get('file') or not record.get('sha256'):
        return
    measured = record.get('measurements',{})
    data = measured.get('rim_clearance',{})
    row = dict(step=step['id'],name=RIM_STAGES[step['operation']]+'轮圈实体到 A 面的无向最小距离',
               group='rim_clearance',file=record['file'],sha256=record['sha256'])
    distance = data.get('minimum_distance_mm')
    if (not measured.get('reopened_verified') or data.get('status')!='measured'
            or data.get('scope')!='whole_rim_body_to_input_surface'):
        yield dict(row,status='not_executed',reason=data.get('reason') or '缺少重开后完整轮圈实体与 A 面的测量。')
        return
    try:
        pair = closest_pair(distance,data.get('first_point_mm'),data.get('second_point_mm'))
    except ValueError:
        yield dict(row,status='not_executed',reason='最近点坐标与距离不一致，需重新测量。')
        return
    reason = '保存重开后测量整个阶段实体。包覆方向及工程判据待核。'
    if distance == 0:
        reason += '零距离无法区分接触和穿透。'
    yield dict(row,**pair,point_labels=['轮圈实体','A 面'],status='pending',actual_mm=distance,reason=reason)


    partition=data.get('partition',{})
    operation=step['operation']
    label=RIM_STAGES[operation]
    try:
        if partition.get('status')!='measured':
            raise ValueError(partition.get('reason') or '缺少分区测量')
        parts=partition['parts']
        verify_rim_parts(operation,measured['volume_mm3'],distance,parts)
    except (KeyError,TypeError,ValueError) as exc:
        yield dict(row,name=label+'分区间距',status='not_executed',reason=str(exc))
        return
    for name in RIM_PARTS[operation]:
        item=parts[name]
        title=RIM_LABELS[name]
        reason='分区实体的无向距离，工程判据待核。'
        if item['minimum_distance_mm']==0:
            reason+='零距离无法区分接触和穿透。'
        yield dict(row,name=label+title+'到 A 面的最小距离',status='pending',reason=reason,
                   point_labels=[title,'A 面'],actual_mm=item['minimum_distance_mm'],
                   first_point_mm=item['first_point_mm'],second_point_mm=item['second_point_mm'])


def middle_clearances(app, doc, folder, inputs, parameters):
    """只读已重开的中间段。外部开关沿用输入角色绑定，在同一全局坐标下测量。"""
    switch = inputs['switch']
    switch_path = switch['input_manifest']['objects'][parameters['switch_binding']]
    face_path = parameters['middle']['boundary']['surface_path']
    body = [{'collection':'Bodies','name':'辐条中间段'}]
    with acquire_document(app,'NewFrom',(folder/switch['file']).resolve()) as other:
        result = {}
        for name, target, binding in [('A面',doc,face_path), ('开关包络',other,switch_path)]:
            try:
                data = measure_open((doc,target),(body,binding))
                result[name] = dict(status='measured',**data)
            except Exception as exc:
                result[name] = dict(status='not_executed',reason=type(exc).__name__+': '+str(exc))
    return dict(switch_sha256=switch['sha256'], targets=result)


def middle_observations(step,record):
    data = record.get('measurements',{}).get('middle_clearances')
    if not data:
        return
    for target in ('A面','开关包络'):
        item = data['targets'][target]
        row = dict(step=step['id'],sha256=record['sha256'],switch_sha256=data['switch_sha256'],
                   name='辐条中间段到'+target+'的最小距离',group='middle_clearance',
                   point_labels=['辐条中间段',target])
        if item['status']!='measured':
            yield dict(row,status='not_executed',reason=item['reason'])
            continue
        distance = item['minimum_distance_mm']
        pair = closest_pair(distance,item['first_point_mm'],item['second_point_mm'])
        reason = '零距离无法区分接触和穿透。' if distance==0 else '无向距离仅用于局部比较，未判定材料侧或整体合规性。'
        yield dict(row,**pair,status='pending',actual_mm=distance,reason=reason)
