"""轮圈桥接：零偏移关联闭合点、端面计算切向和原件耦合设置。

仅操作调用者文档；不拥有保存、任务或业务检查状态。
"""
import json
import math
from importlib.resources import files

from . import cad_frame, reference_rim, rim_end_sections, section_profile, section_pair_profiles
from .rim_guides import _values


def _specification():
    return json.loads(files(__package__).joinpath('reference_rim_bridges.json').read_text(encoding='utf-8'))['bridges']


def corner_indices(vertices, frame, points):
    """用本件十边形的两条轴向和点间距离识别闭合角。仅支持保持截面形状的扫掠。"""
    tol = .001  # mm，拓扑匹配精度
    if (len(vertices) != 10 or len(points) != 10
            or len(frame) != 9 or not all(map(math.isfinite, frame))
            or any(len(p) != dim or not all(map(math.isfinite, p))
                   for group, dim in ((vertices, 2), (points, 3)) for p in group)):
        raise ValueError('轮圈桥接缺少有效的截面、轴系或边界顶点')
    u_axis, v_axis = frame[3:6], frame[6:]
    if (any(abs(math.hypot(*axis)-1) > 1e-6 for axis in (u_axis,v_axis))
            or abs(sum(x*y for x,y in zip(u_axis,v_axis))) > 1e-6):
        raise ValueError('轮圈桥接草图轴系失效')
    top = max(v for _, v in vertices)
    pair = sorted((p for p in vertices if top-p[1] <= tol))
    if len(pair) != 2 or pair[1][0]-pair[0][0] <= tol:
        raise ValueError('轮圈截面上边无法唯一定位')
    left, right = pair
    lowest = min(v for _, v in vertices)
    bottom = [i for i,(_,v) in enumerate(vertices) if v-lowest <= tol]

    def projection(a, b, axis):
        return sum((y-x)*d for x,y,d in zip(a,b,axis))

    # 到两个端点的距离共同确定同一侧的截面顶点。全体点对复核排除折叠和错配。
    expected = [(math.dist(p,left), math.dist(p,right)) for p in vertices]
    matches = []
    for i, a in enumerate(points):
        for j, b in enumerate(points):
            if (abs(math.dist(a,b)-math.dist(left,right)) > tol
                    or projection(a,b,u_axis) <= tol):
                continue
            actual = [(math.dist(p,a), math.dist(p,b)) for p in points]
            mapping = [[k for k, (x,y) in enumerate(actual) if abs(x-u)<=tol and abs(y-v)<=tol]
                       for u,v in expected]
            if any(len(ids) != 1 for ids in mapping) or len({ids[0] for ids in mapping}) != 10:
                continue
            ordered = [points[ids[0]] for ids in mapping]
            if any(projection(ordered[k],tip,v_axis) <= tol for k in bottom for tip in (a,b)):
                continue
            if all(abs(math.dist(p,q)-math.dist(x,y)) <= tol
                   for p,x in zip(vertices,ordered) for q,y in zip(vertices,ordered)):
                matches.append(dict(low_u=i,high_u=j))
    if len(matches) != 1:
        raise ValueError('轮圈端面与本次截面不符或闭合点有多解')
    return matches[0]


def _corners(document, boundary, end):
    clock = end['name'][3:].split('_')[0]
    profile = (section_profile.measure(document) if clock == '9'
               else section_pair_profiles.measure(document, clock, include_clearance=False))
    if profile.get('profile_geometry_valid') != 1:
        raise ValueError('轮圈桥接截面无效：'+end['name'])
    sketch = document.Part.Bodies.Item(reference_rim.BODY).Shapes.Item('Rim'+clock).Sketch
    frame = cad_frame.read(sketch)
    selection = document.Selection
    spa = document.GetWorkbench('SPAWorkbench')
    selection.Clear()
    selection.Add(boundary)
    try:
        selection.Search('Topology.CGMVertex,sel')
        candidates = []
        for i in range(1, selection.Count2+1):
            reference = selection.Item2(i).Reference
            point = _values(spa.GetMeasurable(reference), 'GetPoint', 3)
            candidates.append((point, reference))
    finally:
        selection.Clear()
    indices = corner_indices(profile['vertices_mm'], frame, [p for p,_ in candidates])
    return {side:candidates[index] for side,index in indices.items()}


def pair_corners(spec, corners, caps):
    """保留 12 或 6 点起角约定。另端由两侧顶点与引导点的空间关系推导。"""
    names = [e['name'] for e in spec['ends']]
    fixed, = [e for e in spec['ends'] if 'closing_side' in e]
    seed = fixed['name']
    other, = [name for name in names if name!=seed]
    sides = ('low_u','high_u')
    if fixed['closing_side'] not in sides or not other.startswith('Rim9_'):
        raise ValueError('桥接需要一个 12 或 6 点起角及一个 9 点配对端')
    nearest = {}
    for name in names:
        tip = caps[name]['guide_endpoint_mm']
        left,right = (math.dist(corners[name][side],tip) for side in sides)
        if not abs(left-right)>.001:
            raise ValueError('引导点无法区分两个闭合角：'+name)
        nearest[name] = sides[int(right<left)]
    chosen = {seed:fixed['closing_side']}
    same = nearest[seed]==chosen[seed]
    chosen[other] = next(side for side in sides if (side==nearest[other])==same)
    # 同侧连线与交叉连线的平方和应有唯一较小解。差除以上边长积，得到无量纲余弦。
    a,b = names
    def ordered(name):
        first = chosen[name]
        return corners[name][first],corners[name][next(k for k in sides if k!=first)]
    p,q = ordered(a)
    r,s = ordered(b)
    aligned = math.dist(p,r)**2 + math.dist(q,s)**2
    crossed = math.dist(p,s)**2 + math.dist(q,r)**2
    scale = 2*math.dist(p,q)*math.dist(r,s)
    if not scale>0 or not (crossed-aligned)/scale>1e-6:
        raise ValueError('闭合角配对相交或方向不唯一：'+spec['name'])
    return dict(selected=chosen,nearest_guide=nearest,alignment=(crossed-aligned)/scale)


def _pairing(document, shapes, spec, caps):
    options = {end['name']:_corners(document, shapes.Item(end['name']+'_Boundary'), end)
               for end in spec['ends']}
    coords = {name:{k:v[0] for k,v in values.items()} for name,values in options.items()}
    plan = pair_corners(spec,coords,caps)
    return plan, {name:options[name][side] for name,side in plan['selected'].items()}


def create(document, registered_caps=None):
    part = document.Part
    body = part.Bodies.Item(reference_rim.BODY)
    specs = _specification()
    names = {body.Shapes.Item(i).Name for i in range(1, body.Shapes.Count+1)}
    if any(spec['name'] in names for spec in specs):
        raise ValueError('Rim bridge already exists; inspect prior result before replay')
    caps = rim_end_sections.measure(document)
    if registered_caps is not None:
        rim_end_sections.verify_reopened(registered_caps,caps)
    shapes = part.HybridBodies.Item(rim_end_sections.CONTAINER).HybridShapes
    inputs = []
    expected = {}
    for spec in specs:
        ends = []
        _,chosen = _pairing(document,shapes,spec,caps)
        for end in spec['ends']:
            boundary = shapes.Item(end['name']+'_Boundary')
            face = shapes.Item(end['name']+'_Face')
            expected[end['name']], vertex = chosen[end['name']]
            ends.append((part.CreateReferenceFromObject(boundary), end['orientation'],
                         vertex, face.Elem, end['name']))
        inputs.append((spec['name'], ends))
    for name, ends in inputs:
        part.InWorkObject = body
        feature = part.ShapeFactory.AddNewLoft()
        feature.Name = name
        loft = feature.HybridShape
        loft.SectionCoupling = 3
        loft.Relimitation = 1
        loft.CanonicalDetection = 2
        for boundary, orientation, vertex, _, end_name in ends:
            # 原生工厂将搜索顶点解析为持久关联引用；零偏移不是冻结坐标点。
            point = part.HybridShapeFactory.AddNewPointCoordWithReference(0.0, 0.0, 0.0, vertex)
            point.Name = end_name+'_ClosingPoint'
            part.HybridBodies.Item(rim_end_sections.CONTAINER).AppendHybridShape(point)
            part.UpdateObject(point)
            loft.AddSectionToLoft(boundary, orientation, part.CreateReferenceFromObject(point))
        loft.SetStartFaceForClosing(ends[0][3])
        loft.SetEndFaceForClosing(ends[1][3])
        loft.CompStartSectionTangent = 1
        loft.CompEndSectionTangent = 1
        loft.BooleanOperation = 2
        part.Update()
    result = measure(document)
    for name, position in expected.items():
        if math.dist(result['closing_points'][name]['coordinates_mm'], position) > 1e-6:
            raise ValueError('桥接未使用本次截面选定的闭合点：'+name)
    return result


def _loft(feature):
    """重开后Shapes返回AnyObject，按官方接口查询原生Loft，避免依赖瞬时包装类型。"""
    import pythoncom
    import pywintypes
    import win32com.client
    return win32com.client.Dispatch(feature._oleobj_.QueryInterface(
        pywintypes.IID('{8cd8dac4-103d-0000-0280-020e60000000}'), pythoncom.IID_IDispatch))


def measure(document):
    import pythoncom
    import win32com.client
    part = document.Part
    body = part.Bodies.Item(reference_rim.BODY)
    settings = {}
    for spec in _specification():
        feature = body.Shapes.Item(spec['name'])
        loft = _loft(feature)
        values = {key: getattr(loft, key) for key in ('SectionCoupling', 'CompStartSectionTangent',
                  'CompEndSectionTangent', 'Relimitation', 'CanonicalDetection', 'Context', 'BooleanOperation')}
        if values != dict(SectionCoupling=3, CompStartSectionTangent=1, CompEndSectionTangent=1,
                          Relimitation=1, CanonicalDetection=2, Context=0, BooleanOperation=2):
            raise ValueError('Rim bridge settings differ from declared source semantics')
        if not part.IsUpToDate(feature):
            raise ValueError('Rim bridge is stale: '+spec['name'])
        settings[spec['name']] = values
    result = reference_rim.measure(document)
    result['bridges'] = settings
    shapes = part.HybridBodies.Item(rim_end_sections.CONTAINER).HybridShapes
    spa = document.GetWorkbench('SPAWorkbench')
    points = {}
    caps = rim_end_sections.measure(document)
    result['corner_pairs'] = {}
    for spec in _specification():
        plan,chosen = _pairing(document,shapes,spec,caps)
        result['corner_pairs'][spec['name']] = plan
        loft = _loft(body.Shapes.Item(spec['name']))
        for rank, end in enumerate(spec['ends'], 1):
            point = shapes.Item(end['name']+'_ClosingPoint')
            offsets = [point.X.Value, point.Y.Value, point.Z.Value]
            actual = _values(spa.GetMeasurable(part.CreateReferenceFromObject(point)), 'GetPoint', 3)
            source = _values(spa.GetMeasurable(point.PtRef), 'GetPoint', 3)
            if math.dist(actual,chosen[end['name']][0])>1e-6:
                raise ValueError('桥接闭合点不在本件推导的对应角：'+end['name'])
            if offsets != [0.0, 0.0, 0.0] or math.dist(actual, source) > 1e-6 or not part.IsUpToDate(point):
                raise ValueError('Closing point is not associated at zero offset')
            curve = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_DISPATCH, None)
            orientation = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
            closing = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_DISPATCH, None)
            loft._oleobj_.Invoke(loft._oleobj_.GetIDsOfNames('GetSectionFromLoft'),
                                0, 1, 0, rank, curve, orientation, closing)
            if (not closing.value or orientation.value != end['orientation']
                    or win32com.client.Dispatch(curve.value).DisplayName != end['name']+'_Boundary'):
                raise ValueError('Loft section reference or orientation mismatch')
            closing_ref = win32com.client.Dispatch(closing.value)
            if math.dist(_values(spa.GetMeasurable(closing_ref), 'GetPoint', 3), actual) > 1e-6:
                raise ValueError('Loft does not consume the associated closing point')
            points[end['name']] = {'offset_mm': offsets, 'coordinates_mm': actual,
                                   'source_reference': point.PtRef.DisplayName,
                                   'loft_closing_reference': closing_ref.DisplayName}
    result['closing_points'] = points
    return result
