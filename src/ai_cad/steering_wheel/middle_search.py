"""0056 位移试算。只在临时文档修改两项未锁定的起点约束。"""
import math

from . import cad_frame, clearance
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


def evaluate(app, path, folder, inputs, params, measured):
    targets=measured['targets']
    result=dict(status='not_applicable', trials=[], applied=False)
    if any(row['status']!='measured' for row in targets.values()):
        return dict(result,status='missing_measurement')
    switch=targets['开关包络']
    limits = params.get('middle_limits_mm',{})
    result['limits_mm'] = limits
    if switch['minimum_distance_mm']>0 and switch['minimum_distance_mm']>=limits.get('开关包络',0):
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
                for u,v in candidates(location,spec,targets['A面']['minimum_distance_mm']):
                    cs.Item('方向盘9点位置半径的70%').Dimension.Value=u
                    cs.Item('方向盘高度的60%').Dimension.Value=v
                    doc.Part.Update()
                    if not doc.Part.IsUpToDate(body) or any(cs.Item(i).Status!=0 for i in range(1,cs.Count+1)):
                        raise ValueError('中间段更新失败')
                    a,b=_line(sketch)
                    if max(math.dist(a,[-u,v]),math.dist(b,[end[0]-start[0]-u,end[1]-start[1]+v]))>1e-5:
                        raise ValueError('试算位置读回不一致')
                    row=dict(u_mm=u,v_mm=v)
                    for label,target in [('A面',doc),('开关包络',other)]:
                        ref=targets[label]
                        pair=clearance.measure_open((doc,target),(ref['first_object']['path'],ref['second_object']['path']))
                        row[label]=pair['minimum_distance_mm']
                    result['trials'].append(row)
                    if meets_limits(row,limits):
                        return dict(result,status='eligible',selected=row)
                    if not limits and min(row['A面'],row['开关包络'])>0:
                        return dict(result,status='positive_pair')
                    result['status']='limits_not_met' if limits else 'no_positive_pair'
            except Exception as error:
                return dict(result,status='technical_error',reason=type(error).__name__+': '+str(error))
    return result


def meets_limits(row,limits):
    return set(limits)=={'A面','开关包络'} and all(
        type(limits[k]) in (int,float) and 0<limits[k]<math.inf
        and math.isfinite(row[k]) and row[k]>=limits[k] for k in limits)


def apply_selected(app,path,search,parameters):
    """只更新本步工作文件，失败沿用执行器的不确定结果隔离。"""
    import hashlib
    from .cad_documents import save_document
    chosen=search['selected']
    if not meets_limits(chosen,parameters['middle_limits_mm']) or not parameters['search_middle_position']:
        raise ValueError('中间段候选缺少双侧间距依据')
    digest=hashlib.sha256(path.read_bytes()).digest()
    with acquire_document(app,'Open',path) as doc:
        cs=_sketch(doc).Constraints
        cs.Item('方向盘9点位置半径的70%').Dimension.Value=chosen['u_mm']
        cs.Item('方向盘高度的60%').Dimension.Value=chosen['v_mm']
        doc.Part.Update()
        verify_position(doc,chosen,parameters['middle'])
        save_document(doc,path,previous_sha256=digest)


def verify_position(doc,chosen,spec):
    sketch=_sketch(doc)
    start,end=_line(sketch)
    expected=[-chosen['u_mm'],chosen['v_mm']]
    tip=[x+b-a for x,a,b in zip(expected,spec['start_mm'],spec['end_mm'],strict=True)]
    if (math.dist(start,expected)>1e-5 or math.dist(end,tip)>1e-5 or
            any(sketch.Constraints.Item(i).Status!=0 for i in range(1,sketch.Constraints.Count+1))):
        raise ValueError('中间段候选草图读回不一致')
