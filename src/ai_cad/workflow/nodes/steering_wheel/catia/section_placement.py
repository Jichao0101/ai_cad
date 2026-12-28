"""R05 三站截面定位。全部长度在设计坐标系以毫米表示。"""
from ai_cad.operators.cad.construction import ops
import math
from .datum import dot, unit, vector
from .inputs import resolve_object


def frame_axes(frame):
    if len(frame) != 9:
        raise ValueError('缺少 9 点草图坐标系')
    origin, y, z = vector(frame[:3]), vector(frame[3:6]), vector(frame[6:])
    if max(abs(math.dist(v,[0,0,0])-1) for v in (y,z)) > 1e-7 or abs(dot(y,z)) > 1e-7:
        raise ValueError('9 点草图轴系不正交或未归一化')
    x = unit([y[1]*z[2]-y[2]*z[1],y[2]*z[0]-y[0]*z[2],y[0]*z[1]-y[1]*z[0]])
    return origin,x,y,z


def observe(doc, surface_path, frame):
    """在 06 重开后的临时副本上分别求 ZX 和 ZY 截线的外侧极值。"""
    from .native_datum import _point_candidates
    origin,x,y,z = frame_axes(frame)
    part = doc.Part
    surface = resolve_object(part,surface_path)
    make = ops().wireframe(part)
    ref = ops().references(part)
    body = ops().groups(part).Add()

    def append(feature):
        body.AppendHybridShape(feature)
        part.UpdateObject(feature)
        if not part.IsUpToDate(feature):
            raise ValueError('截面定位辅助几何未更新')
        return feature

    extremes, residuals = {}, {}
    center = ellipse = None
    for normal,axis,clocks in ((y,x,('12','6')), (x,y,('9',))):
        plane = append(make.AddNewPlaneEquation(*normal,dot(origin,normal)))
        curve = append(make.AddNewIntersection(ref(plane),ref(surface)))
        for clock in clocks:
            maximum = clock=='6'
            feature = append(make.AddNewExtremum(ref(curve),make.AddNewDirectionByCoord(*axis),int(maximum)))
            points = _point_candidates(doc,feature)
            if len(points)!=1:
                raise ValueError(clock+' 点截线外侧极值不唯一')
            relative = [a-b for a,b in zip(vector(points[0][0]),origin)]
            u = dot(relative,axis)
            residuals[clock] = dot(relative,normal)
            if abs(residuals[clock])>.001 or (u if maximum else -u)<=0:
                raise ValueError(clock+' 点极值不在对应截面或方向错误')
            extremes[clock] = [u,dot(relative,z)]
            if clock=='12':
                center = circle_center(doc,curve,origin,x,z,extremes['12'])
                if center is None:
                    from .section_ellipse import observe_ellipse
                    ellipse = observe_ellipse(doc,curve,body,origin,x,z,extremes['12'])
    return dict(circle12_uv_mm=center,ellipse12=ellipse,frame9=frame,
                extremes_uv_mm=extremes,plane_residual_mm=residuals)

def _covers_circle(arcs, radius, tol):
    """把各弧统一为逆时针区间。中点区分互补弧，逐个接缝排除重叠和缺口。"""
    intervals = []
    for angles, length in arcs:
        start, mid, end = angles
        span = length / radius
        if not tol < length <= math.tau*radius+tol:
            return False
        def near(a, b):
            return abs(math.remainder(a-b, math.tau))*radius <= tol
        if not near(start+span/2, mid):
            start, end = end, start
        if not near(start+span/2, mid) or not near(start+span, end):
            return False
        intervals.append((start % math.tau, span))
    intervals.sort()
    for i,(start,span) in enumerate(intervals):
        following = intervals[i+1][0] if i+1<len(intervals) else intervals[0][0]+math.tau
        if abs(start+span-following)*radius > tol:
            return False
    return bool(intervals) and abs(math.fsum(n for _,n in intervals)-math.tau)*radius <= tol


def circle_center(doc, curve, origin, x, z, extreme):
    """在截面内验证原生圆弧共心、等径且恰好覆盖一圈，不拟合非圆轮廓。"""
    from .rim_guides import _topology, _values
    spa = ops().metrology(doc)
    tol = 1e-5
    arcs = []
    center = None
    for ref in _topology(doc,curve,'CGMEdge'):
        edge = spa.GetMeasurable(ref)
        try:
            radius = float(edge.Radius)
        except Exception:
            continue
        if not math.isfinite(radius) or radius <= tol:
            continue
        xyz = _values(edge,'GetCenter',3)
        delta = [a-b for a,b in zip(xyz,origin)]
        u,v = dot(delta,x),dot(delta,z)
        if u >= 0 or math.dist([u-radius,v],extreme) >= .001:
            continue
        projected = [u*a+v*b for a,b in zip(x,z)]
        if math.dist(delta,projected)>tol:
            return None
        if center is None:
            center, r = [u,v], radius
        if math.dist(center,[u,v]) > tol or abs(radius-r) > tol:
            return None
        samples = _values(edge,'GetPointsOnCurve',9)
        angles = []
        for i in (0,3,6):
            offset = [a-b for a,b in zip(samples[i:i+3],origin)]
            du,dv = dot(offset,x)-center[0],dot(offset,z)-center[1]
            if abs(math.hypot(du,dv)-r) > tol:
                return None
            angles.append(math.atan2(dv,du))
        arcs.append((angles,float(edge.Length)))
    return center if center and _covers_circle(arcs,r,tol) else None


TRIALS = {
    'center12_u_mm': '12 点中心在设计 X 轴上的坐标（负值）',
    'center12_v_mm': '12 点中心高度（设计 Z）',
    'center9_v_mm': '9 点中心高度（设计 Z）',
    'center6_v_mm': '6 点中心高度（设计 Z）',
    'seam_drop_mm': '三站分缝下移量（明确居中时填 0）',
}


def observed_center(observation):
    return observation.get('circle12_uv_mm') or (observation.get('ellipse12') or {}).get('center_uv_mm')


def required(observation):
    return [key for key in TRIALS if not (key.startswith('center12_') and observed_center(observation))]


def derive(observation, trials, *, partial=False):
    """由截面内欧氏距离和给定高度求内侧解。竖向依据缺失时只接受显式试验。"""
    from decimal import Decimal, ROUND_HALF_UP
    keys = required(observation)
    for key in keys:
        if key not in trials:
            if partial:
                break
            raise ValueError('缺少'+TRIALS[key])
        value = trials[key]
        if type(value) not in (int,float) or not math.isfinite(value):
            raise ValueError('截面定位试验值必须为有限数')
    extremes = observation['extremes_uv_mm']
    u12,v12 = observed_center(observation) or (trials.get('center12_u_mm'),trials.get('center12_v_mm'))
    if u12 is not None and not extremes['12'][0]<u12<0:
        raise ValueError('12 点中心须在外侧极值与原点之间')
    if v12 is not None and v12<=0:
        raise ValueError('当前截面定位只支持正高度')
    if u12 is None or v12 is None:
        return
    length = math.dist([u12,v12],extremes['12'])
    centers = {'12':[u12,v12]}
    for clock in ('9','6'):
        v = trials.get('center'+clock+'_v_mm')
        if v is None:
            return
        u0,v0 = extremes[clock]
        dz = abs(v-v0)
        if not 0<v or not dz<length:
            raise ValueError(f'{clock} 点高度需为正，且与极值高度 {v0:.6f} mm 之差须小于 L1 {length:.6f} mm')
        inward = math.sqrt((length-dz)*(length+dz))
        if not inward<abs(u0):
            raise ValueError(clock+' 点内移后越过设计原点')
        centers[clock] = [u0-math.copysign(inward,u0),v]
    drop = trials.get('seam_drop_mm')
    if drop is None:
        return
    if not 0<=drop<min(v for u,v in centers.values()):
        raise ValueError('下移量须非负且小于各站原始高度')
    def rounded(value):
        return float(Decimal(str(value)).quantize(Decimal('0.1'),rounding=ROUND_HALF_UP))
    targets = {clock:[rounded(u),rounded(v-drop)] for clock,(u,v) in centers.items()}
    for clock,(u,v) in targets.items():
        if not (0 < abs(u) < abs(extremes[clock][0]) and v>0):
            raise ValueError(clock+' 点取整后定位越界')
    return dict(length_mm=length,centers_uv_mm=centers,drop_mm=drop,targets_uv_mm=targets)


def position_spec(spec,clock,uv):
    """同步平移初始化点和两条定位约束，保留形状尺寸与只读测量。"""
    from copy import deepcopy
    result = deepcopy(spec)
    constraints = {c['name']:c for c in result['constraints']}
    offsets = [constraints[name] for name in dimension_names(clock)]
    if len(uv)!=2 or not all(type(v) in (int,float) and math.isfinite(v) for v in uv):
        raise ValueError('截面中心必须是两个有限坐标')
    sign = 1 if clock=='6' else -1
    if sign*uv[0]<=0 or uv[1]<=0 or any(c['mode']!=0 for c in offsets):
        raise ValueError('截面中心方向或定位约束模式错误')
    start = [sign*offsets[0]['dimension'],offsets[1]['dimension']]
    for c,value in zip(offsets,uv):
        c['dimension'] = abs(value)
    for name,point in result['points'].items():
        result['points'][name] = [p+(v-old) for p,v,old in zip(point,uv,start)]
    return result


def dimension_names(clock):
    return ('偏移.160','偏移.164') if clock=='9' else ('偏移.86','偏移.84')


def read_position(sketch,clock,spec,prefix):
    from .section_profile import _coordinates
    lines = {line['name'] for line in spec['lines'] if line['construction']}
    result = []
    for i,name in enumerate(dimension_names(clock)):
        definition = next(c for c in spec['constraints'] if c['name']==name)
        line_name, = lines.intersection(definition['refs'])
        line = sketch.GeometricElements.Item(prefix+line_name)
        a,b = (_coordinates(point)[i] for point in (line.StartPoint,line.EndPoint))
        constraint = sketch.Constraints.Item(name)
        if not (constraint.Mode==0 and abs(a-b)<1e-5 and abs(abs(a)-constraint.Dimension.Value)<1e-5):
            raise ValueError(clock+' 点定位线与驱动尺寸不一致')
        result.append(a)
    return result
