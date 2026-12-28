"""辐条工艺覆盖量。由本次已更新的草图或实体边界计算，不产生产品尺寸要求。"""
from ai_cad.operators.cad.construction import ops
import math

from . import cad_frame
from .datum import dot, unit, vector
from .native_datum import _values
from .rim_guides import _topology

# 沿用草图端点合并精度，保留两倍数值隔离，防止端面重合。
MODEL_MM = .001


def normal(sketch):
    frame = cad_frame.read(sketch)
    x,y = frame[3:6],frame[6:]
    return frame[:3], unit([x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]])


def projected_bounds(edges, origin, direction):
    """弧上任一点至两端距离之和不大于弧长，投影界取对应椭球支撑值。"""
    origin,axis = vector(origin),unit(direction)
    lo,hi = math.inf,-math.inf
    for start,end,length in edges:
        a,b = vector(start),vector(end)
        delta = [y-x for x,y in zip(a,b)]
        chord = math.dist(a,b)
        if not math.isfinite(length) or length<=0 or chord>length+MODEL_MM:
            raise ValueError('投影边弧长与端点不符')
        mid = dot([(x+y)/2-z for x,y,z in zip(a,b,origin)],axis)
        radius = math.sqrt(max(0.,length**2-chord**2)+dot(delta,axis)**2)/2
        lo,hi = min(lo,mid-radius),max(hi,mid+radius)
    if not all(map(math.isfinite,(lo,hi))):
        raise ValueError('缺少可测的工艺边界')
    return lo,hi


def span(doc, feature, frame, label, records):
    spa = ops().metrology(doc)
    edges = []
    for ref in _topology(doc,feature,'CGMEdge'):
        edge = spa.GetMeasurable(ref)
        points = _values(edge,'GetPointsOnCurve',9)
        edges.append((points[:3],points[6:],edge.Length))
    lo,hi = projected_bounds(edges,*frame)
    if label.endswith('_retention') and lo <= MODEL_MM:
        raise ValueError(label+' 无法确认单向保留域覆盖，检查草绘面方向和边界')
    distance = max(abs(lo),abs(hi)) + 2*MODEL_MM
    records[label] = dict(edge_count=len(edges),lower_mm=lo,upper_mm=hi,extent_mm=distance)
    return distance


def support_span(doc, body, profile, direction, label, records):
    from .native_datum import _direction_vector
    frame = normal(profile)
    if abs(dot(frame[1],_direction_vector(direction))) < 1-1e-7:
        raise ValueError('中性面拉伸方向与草绘法向不平行')
    return span(doc, body, frame, label, records)


def retention_pad(part, name):
    body = part.Bodies.Item('辐条'+name+'段')
    return body.Shapes.Item(name+'段边界保留').Body.Shapes.Item(name+'段边界保留域')


def trial_depth(v, length, spec):
    """中间段线段任一点的高度变化不超过全长，薄壁再计较厚一侧。"""
    wall = max(spec['wall_1_mm'],spec['wall_2_mm'])
    if not all(math.isfinite(x) and x>0 for x in (v,length,wall)) or v<=length+wall:
        raise ValueError('不能确认中间段位于保留域正侧')
    return v+length+wall+2*MODEL_MM


def verify_reopened(part, spans, trial=None, middle=None):
    support = ops().groups(ops().groups(part).Item('工作界面')).Item('4.辐条结构创建')
    result = {}
    def check(key, values):
        expected = spans[key]['extent_mm']
        if trial is not None and key=='middle_retention':
            expected = trial_depth(trial['v_mm'],trial.get('length_mm',middle['length_mm']),middle)
        target = [-expected,expected] if key=='rim_neutral' else [expected]*len(values)
        if not all(math.isclose(v,t,rel_tol=0,abs_tol=1e-6) for v,t in zip(values,target,strict=True)):
            raise ValueError(key+' 工艺尺寸重开不一致')
        result[key] = values
    for role,name in [('middle','中间'),('baffle','辐板'),('rim','轮圈')]:
        pad = retention_pad(part,name)
        if pad.DirectionOrientation != 0:
            raise ValueError(name+'保留域方向不符')
        check(role+'_retention',[pad.FirstLimit.Dimension.Value])
        if role!='rim':
            blank = part.Bodies.Item('辐条'+name+'段').Shapes.Item('凸台.2' if role=='middle' else '凸台.3')
            if not blank.IsSymmetric:
                raise ValueError(name+'薄壁双向约束丢失')
            check(role+'_blank',[blank.FirstLimit.Dimension.Value,blank.SecondLimit.Dimension.Value])
        feature = support.HybridShapes.Item('辐条'+name+'段中性'+('线' if role=='rim' else '面'))
        check(role+'_neutral',[feature.BeginOffset.Value,feature.EndOffset.Value])
    return result
