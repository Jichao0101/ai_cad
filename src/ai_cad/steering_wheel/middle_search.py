"""0056 在工作副本求解中间段位置，局部填充目标另试算线长。"""
import math

from . import cad_frame, clearance, spoke_extent
from .cad_documents import acquire_document
from .section_profile import _coordinates


def wall_location(frame, point, start, end):
    """用真实草图轴系把全局最近点分解为沿线、法向和出平面三项。"""
    if len(frame)!=9 or len(point)!=3 or len(start)!=2 or len(end)!=2:
        raise ValueError('定位坐标维数不符')
    if not all(math.isfinite(x) for row in (frame,point,start,end) for x in row):
        raise ValueError('定位坐标无效')
    y,z=frame[3:6],frame[6:]
    def dot(a,b):
        return sum(i*j for i,j in zip(a,b,strict=True))
    if max(abs(dot(y,y)-1),abs(dot(z,z)-1),abs(dot(y,z)))>1e-7:
        raise ValueError('草图轴系无效')
    delta=[x-o for x,o in zip(point,frame[:3])]
    u,v=dot(delta,y)-start[0],dot(delta,z)-start[1]
    length=math.dist(start,end)
    if length<=1e-6:
        raise ValueError('中间段长度无效')
    dx,dy=[(b-a)/length for a,b in zip(start,end)]
    return dict(along_mm=u*dx+v*dy,normal_mm=-u*dy+v*dx,length_mm=length,
                plane_offset_mm=math.dist(delta,[dot(delta,y)*a+dot(delta,z)*b for a,b in zip(y,z)]))


def candidates(location, spec, gap):
    """仅处理对称薄壁的侧面内点。以当前无向距离限制试算跨度，不赋予工程含义。"""
    along,n=location['along_mm'],location['normal_mm']
    if (not math.isfinite(gap) or gap<=0 or not 0<along<location['length_mm']
            or spec['wall_1_mm']!=spec['wall_2_mm']
            or abs(abs(n)-spec['wall_1_mm'])>1e-5):
        return
    angle=math.radians(spec['angle_deg'])
    for i in range(1,5):
        shift=math.copysign(gap*i/4,n)
        u=spec['position_u_mm']+shift*math.sin(angle)
        v=spec['position_v_mm']-shift*math.cos(angle)
        if min(u,v)<=0:
            break
        yield u,v


def _sketch(doc):
    return doc.Part.HybridBodies.Item('工作界面').HybridBodies.Item(
        '4.辐条结构创建').HybridSketches.Item('中间段草绘图')


def _line(sketch):
    lines=[obj for i in range(1,sketch.GeometricElements.Count+1)
           if (obj:=sketch.GeometricElements.Item(i))._oleobj_.GetTypeInfo().GetDocumentation(-1)[0]=='Line2D']
    if len(lines)!=1:
        raise ValueError('中间段直线不唯一')
    return _coordinates(lines[0].StartPoint),_coordinates(lines[0].EndPoint)


def select_position(initial, trials, limits, priority):
    """只在双下限满足时比较。优先保留原位置，避免数值噪声产生无效移动。"""
    best = initial if meets_limits(initial,limits) else None
    for row in trials:
        if not meets_limits(row,limits):
            continue
        if best is None or (priority and row[priority]>best[priority]+1e-5):
            best=row
    return best


def refinements(anchor, location, spec, objective):
    """以单侧壁厚限制切向探索范围。开关侧受限时继续沿侧壁法向探索。"""
    angle=math.radians(spec['angle_deg'])
    if objective=='A面':
        # 沿线退让最近端点。沿 u 增大方向即草图横坐标减小。
        sign=1 if location['along_mm']>location['length_mm']/2 else -1
        du,dv=sign*math.cos(angle),sign*math.sin(angle)
        span=min(spec['wall_1_mm'],location['length_mm']/2)
    else:
        if abs(location['normal_mm'])<1e-5:
            return
        sign=math.copysign(1,location['normal_mm'])
        du,dv=sign*math.sin(angle),-sign*math.cos(angle)
        span=min(spec['wall_1_mm'],anchor['A面'])
    for fraction in (1/64,1/16,1/4,1):
        u,v=anchor['u_mm']+du*span*fraction,anchor['v_mm']+dv*span*fraction
        if min(u,v)<=0:
            break
        yield u,v


def contact_offsets(anchor, spec):
    """测得零间距时没有穿透深度，沿可用余量法向推进，同时沿壁面两侧试探。"""
    angle = math.radians(spec['angle_deg'])
    span = min(spec['wall_1_mm'], spec['length_mm']/2)
    for fraction in (.5, .75, .25):
        normal = min(anchor['A面'], span)*fraction
        for tangent in (0, -span/4, span/4, -span/2, span/2):
            for sign in (1,-1):
                u = anchor['u_mm'] + sign*normal*math.sin(angle) + tangent*math.cos(angle)
                v = anchor['v_mm'] - sign*normal*math.cos(angle) + tangent*math.sin(angle)
                if min(u,v)>0:
                    yield u,v


def growth_candidates(anchor, spec):
    # 一次局部搜索限制在现有单侧壁厚内。分别固定起点和终点，不改变方向或壁厚。
    span=min(spec['wall_1_mm'],spec['wall_2_mm'],spec['length_mm']/2)
    angle=math.radians(spec['angle_deg'])
    for fraction in (1/64,1/16,1/4,1):
        extra=span*fraction
        for move in (0.,extra):
            yield (anchor['u_mm']+move*math.cos(angle),anchor['v_mm']+move*math.sin(angle),
                   spec['length_mm']+extra)


def middle_volume(doc):
    part=doc.Part
    body=part.Bodies.Item('辐条中间段')
    obj=doc.GetWorkbench('SPAWorkbench').GetMeasurable(part.CreateReferenceFromObject(body))
    volume=float(obj.Volume)*1e9
    if not math.isfinite(volume) or volume<=0:
        raise ValueError('中间段实体体积无效')
    return volume


def evaluate(app, path, folder, inputs, params, measured):
    targets=measured['targets']
    result=dict(status='not_applicable', trials=[], applied=False)
    if any(row['status']!='measured' for row in targets.values()):
        return dict(result,status='missing_measurement')
    switch=targets['开关包络']
    limits = params.get('middle_limits_mm',{})
    result['limits_mm'] = limits
    priority=params.get('middle_priority')
    switch_ok=switch['minimum_distance_mm']>0 and switch['minimum_distance_mm']>=limits.get('开关包络',0)
    a_ok=targets['A面']['minimum_distance_mm']>=limits.get('A面',0)
    if switch_ok and (len(limits)!=2 or (a_ok and not priority)):
        return result
    spec=params['middle']
    with acquire_document(app,'NewFrom',path.resolve()) as doc:
        with acquire_document(app,'NewFrom',(folder/inputs['switch']['file']).resolve()) as other:
            try:
                sketch=_sketch(doc)
                start,end=_line(sketch)
                if max(math.dist(start,spec['start_mm']),math.dist(end,spec['end_mm']))>1e-5:
                    raise ValueError('起点或终点与本次请求不符')
                location=wall_location(cad_frame.read(sketch),switch['first_point_mm'],start,end)
                result['location']=location
                body=doc.Part.Bodies.Item('辐条中间段')
                cs=sketch.Constraints
                initial=dict(u_mm=-start[0],v_mm=start[1],**{k:r['minimum_distance_mm'] for k,r in targets.items()})
                if priority=='volume_mm3':
                    initial['volume_mm3']=middle_volume(doc)
                    initial['length_mm']=spec['length_mm']
                result['initial']=initial
                locations={}
                def trial(u,v,length=None):
                    if length is None and abs(v-initial['v_mm'])+abs(u-initial['u_mm'])<1e-7:
                        return
                    if length is None and (u,v) in locations:
                        return
                    positions={}
                    cs.Item('方向盘9点位置半径的70%').Dimension.Value=u
                    cs.Item('方向盘高度的60%').Dimension.Value=v
                    if length is not None:
                        cs.Item('长度.433').Dimension.Value=length
                    depth = spoke_extent.trial_depth(v,length or spec['length_mm'],spec)
                    spoke_extent.retention_pad(doc.Part,'中间').FirstLimit.Dimension.Value = depth
                    doc.Part.Update()
                    if not doc.Part.IsUpToDate(body) or any(cs.Item(i).Status!=0 for i in range(1,cs.Count+1)):
                        raise ValueError('中间段更新失败')
                    a,b=_line(sketch)
                    scale=(length or spec['length_mm'])/spec['length_mm']
                    if max(math.dist(a,[-u,v]),math.dist(b,[(end[0]-start[0])*scale-u,(end[1]-start[1])*scale+v]))>1e-5:
                        raise ValueError('试算位置读回不一致')
                    row=dict(u_mm=u,v_mm=v)
                    for label,target in [('A面',doc),('开关包络',other)]:
                        ref=targets[label]
                        pair=clearance.measure_open((doc,target),(ref['first_object']['path'],ref['second_object']['path']))
                        row[label]=pair['minimum_distance_mm']
                        positions[label]=pair['first_point_mm']
                    if priority=='volume_mm3':
                        row['volume_mm3']=middle_volume(doc)
                        row['length_mm']=math.dist(a,b)
                    if meets_limits(row,limits):
                        from .reference_spoke_bridges import verify_middle_supports
                        try:
                            verify_middle_supports(doc,params['middle_supports'])
                            row['bridge_supports']='verified'
                        except ValueError as exc:
                            row.update(bridge_supports='unavailable',reason=str(exc))
                    result['trials'].append(row)
                    locations[(u,v)]=(a,b,positions)

                if not switch_ok:
                    for u,v in candidates(location,spec,initial['A面']):
                        trial(u,v)
                        row=result['trials'][-1]
                        if meets_limits(row,limits) and not priority:
                            return dict(result,status='eligible',selected=row)
                        if not limits and min(row['A面'],row['开关包络'])>0:
                            return dict(result,status='positive_pair')
                trials=result['trials']
                if len(limits)==2:
                    # 先解决开关侧，再以该位置的最近点确定沿线退让方向。
                    anchor=select_position(initial,trials,limits,priority)
                    if anchor is None:
                        anchor=max([initial,*trials],key=lambda r:(r['开关包络'],r['A面']))
                    objective='A面' if anchor['A面']<limits['A面'] else (
                        '开关包络' if anchor['开关包络']<limits['开关包络'] else priority)
                    # 体积目标下，双侧间距都满足后再沿局部切向和法向试探。
                    directions = ('A面','开关包络') if objective=='volume_mm3' else ((objective,) if objective else ())
                    for objective in directions:
                        a,b,points=locations.get((anchor['u_mm'],anchor['v_mm']),
                            (start,end,{k:t['first_point_mm'] for k,t in targets.items()}))
                        hit=wall_location(cad_frame.read(sketch),points[objective],a,b)
                        result.setdefault('refinements',[]).append(dict(objective=objective,location=hit))
                        for u,v in refinements(anchor,hit,spec,objective):
                            trial(u,v)
                            if priority=='volume_mm3':
                                x,y=2*anchor['u_mm']-u,2*anchor['v_mm']-v
                                if min(x,y)>0:
                                    trial(x,y)
                    best=select_position(initial,trials,limits,priority)
                    if best is None and priority=='volume_mm3' and not switch_ok:
                        # 同为零时，回到已测的、最接近 A 面且仍满足下限的位置。
                        viable = [row for row in trials if row['A面'] >= limits['A面']]
                        if viable:
                            edge = min(viable,key=lambda row:row['A面'])
                            result['contact_retry'] = dict(anchor_mm=[edge['u_mm'],edge['v_mm']], attempts=0)
                            for u,v in contact_offsets(edge,spec):
                                trial(u,v)
                                result['contact_retry']['attempts'] += 1
                                best=select_position(initial,trials,limits,priority)
                                if best is not None:
                                    break
                    if priority=='volume_mm3' and best is not None:
                        for u,v,length in growth_candidates(best,spec):
                            trial(u,v,length)
                        best=select_position(initial,trials,limits,priority)
                    if best is initial:
                        return dict(result,status='retained')
                    if best is not None:
                        return dict(result,status='eligible',selected=best)
                result['status']='limits_not_met' if limits else 'no_positive_pair'
            except Exception as error:
                return dict(result,status='technical_error',reason=type(error).__name__+': '+str(error))
    return result


def meets_limits(row,limits):
    return row.get('bridge_supports')!='unavailable' and set(limits)=={'A面','开关包络'} and all(
        type(limits[k]) in (int,float) and 0<limits[k]<math.inf
        and math.isfinite(row[k]) and row[k]>=limits[k] for k in limits)


def apply_selected(app,path,search,parameters):
    """只更新本步工作文件，失败沿用执行器的不确定结果隔离。"""
    import hashlib
    from .cad_documents import save_document
    chosen=search['selected']
    if (not meets_limits(chosen,parameters['middle_limits_mm']) or not parameters['search_middle_position']
            or chosen.get('bridge_supports')!='verified'):
        raise ValueError('中间段候选缺少双侧间距依据')
    digest=hashlib.sha256(path.read_bytes()).digest()
    with acquire_document(app,'Open',path) as doc:
        set_position(doc,chosen,parameters)
        save_document(doc,path,previous_sha256=digest)


def set_position(doc,chosen,parameters):
    cs=_sketch(doc).Constraints
    cs.Item('方向盘9点位置半径的70%').Dimension.Value=chosen['u_mm']
    cs.Item('方向盘高度的60%').Dimension.Value=chosen['v_mm']
    if 'length_mm' in chosen:
        if parameters.get('middle_priority')!='volume_mm3':
            raise ValueError('仅局部填充目标允许调整中间段长度')
        cs.Item('长度.433').Dimension.Value=chosen['length_mm']
    spec = parameters['middle']
    depth = spoke_extent.trial_depth(chosen['v_mm'],chosen.get('length_mm',spec['length_mm']),spec)
    spoke_extent.retention_pad(doc.Part,'中间').FirstLimit.Dimension.Value = depth
    doc.Part.Update()
    verify_position(doc,chosen,parameters['middle'])


def verify_position(doc,chosen,spec):
    sketch=_sketch(doc)
    start,end=_line(sketch)
    expected=[-chosen['u_mm'],chosen['v_mm']]
    scale=chosen.get('length_mm',spec['length_mm'])/spec['length_mm']
    tip=[x+(b-a)*scale for x,a,b in zip(expected,spec['start_mm'],spec['end_mm'],strict=True)]
    if (math.dist(start,expected)>1e-5 or math.dist(end,tip)>1e-5 or
            any(sketch.Constraints.Item(i).Status!=0 for i in range(1,sketch.Constraints.Count+1))):
        raise ValueError('中间段候选草图读回不一致')
