"""B10原点与轴系：知识树0030–0034的关联构造，不以坐标快照替代父项。

输入对象已经在调用者的工作Part内。原点规则为知识树的辅助平面求交方式；
种子点如何从A面选取、偏置/最小距离参考分支由上游负责，不在这里猜测。
"""
import math

from .datum import dot, unit, vector
from .inputs import resolve_object


CONTAINER = 'B10_AssociativeOrigin'
AXIS = 'B10_AssociativeAxis'


def validate(parameters):
    """所有几何支撑和方向均须显式给定，容差只用于构造一致性。"""
    expected = {'symmetry_path', 'column_path', 'seed_path', 'bottom_path',
                'line_limits_mm', 'allow_non_coplanar', 'positive_y', 'positive_z'}
    if 'nine_seed_mm' in parameters:
        expected = (expected-{'positive_z'}) | {'nine_seed_mm'}
        vector(parameters['nine_seed_mm'])
    if set(parameters) != expected:
        raise ValueError('Native datum requires exactly: ' + ', '.join(sorted(expected)))
    limits = parameters['line_limits_mm']
    if (not isinstance(limits, list) or len(limits) != 2
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in limits)
            or limits[0] >= limits[1]):
        raise ValueError('Line limits must be two increasing finite millimetre values')
    if type(parameters['allow_non_coplanar']) is not bool:
        raise ValueError('Noncoplanar policy must be explicit boolean')
    if 'nine_seed_mm' in parameters:
        return unit(parameters['positive_y']), None
    y, z = unit(parameters['positive_y']), unit(parameters['positive_z'])
    if abs(dot(y, z)) > 1e-8:
        raise ValueError('Expected Y/Z orientation references must be orthogonal')
    return y, z


def _values(obj, method, count):
    import pythoncom
    import win32com.client
    values = win32com.client.VARIANT(
        pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0] * count)
    obj._oleobj_.Invoke(obj._oleobj_.GetIDsOfNames(method), 0, 1, 0, values)
    result = list(values.value)
    if not all(math.isfinite(v) for v in result):
        raise ValueError('Non-finite CAD values: ' + method)
    return result


def _point_candidates(doc, feature):
    """保留顶点引用与位置，合并同位置拓扑顶点；引用只在当前COM线程内使用。"""
    selection = doc.Selection
    selection.Clear()
    selection.Add(feature)
    try:
        selection.Search('Topology.CGMVertex,sel')
        references = [selection.Item2(i).Reference for i in range(1, selection.Count2 + 1)]
    finally:
        selection.Clear()
    spa = doc.GetWorkbench('SPAWorkbench')
    points = []
    for ref in references:
        point = _values(spa.GetMeasurable(ref), 'GetPoint', 3)
        if not any(math.dist(point, previous[0]) < 1e-6 for previous in points):
            points.append((point, ref))
    return points


def _unique_point(doc, feature, label='Origin intersection'):
    """原点多交点必须交回上游处理，不能取首个顶点悄悄改变原点规则。"""
    points = _point_candidates(doc, feature)
    if len(points) != 1:
        raise ValueError(label + ' must contain one unique point; found ' + str(len(points)))
    return points[0][0]


def _minimum_candidate(doc, extremum, plane_measure, minimum):
    """复杂曲面可能产生多个极值，只接受与独立全局最短距离一致的唯一点。"""
    candidates = _point_candidates(doc, extremum)
    matches = [reference for _, reference in candidates
               if abs(float(plane_measure.GetMinimumDistance(reference)) - minimum) <= 1e-5]
    if len(matches) != 1:
        raise ValueError('Surface extremum must have one unique global minimum candidate; found ' + str(len(matches)))
    return matches[0]


def local_senses(origin, seed, y, column):
    """本路线的 9 点位于负 Y 且高于底部；局部方向不声明车辆坐标。"""
    delta = [a-b for a,b in zip(vector(seed),vector(origin))]
    y, z = unit(y), unit(column)
    height = dot(delta,z)
    if abs(dot(y,z)) > 1e-8 or dot(delta,y) >= -1e-5 or abs(height) <= 1e-5:
        raise ValueError('9 点极值与底部交点不能确定局部轴向')
    return z if height > 0 else [-v for v in z]


def _origin_evidence(doc, parameters, support, origin, y, z):
    part = doc.Part
    ref = part.CreateReferenceFromObject
    spa = doc.GetWorkbench('SPAWorkbench')
    def bound(role):
        return ref(resolve_object(part,parameters[role+'_path']))
    point = spa.GetMeasurable(ref(support.HybridShapes.Item('OriginPoint')))
    residuals = {role:float(point.GetMinimumDistance(target)) for role,target in (
        ('symmetry',bound('symmetry')), ('bottom',bound('bottom')),
        ('crossing',ref(support.HybridShapes.Item('OriginLine'))))}
    if any(not math.isfinite(v) or not 0 <= v <= 1e-5 for v in residuals.values()):
        raise ValueError('原点偏离对称面、底部支撑或相交线')
    seed = _values(spa.GetMeasurable(bound('seed')), 'GetPoint', 3)
    column = _values(spa.GetMeasurable(bound('column')), 'GetDirection', 3)
    expected = local_senses(origin,seed,parameters['positive_y'],column)
    if (math.dist(seed,parameters['nine_seed_mm']) > 1e-6 or math.dist(z,expected) > 1e-8
            or math.dist(y,unit(parameters['positive_y'])) > 1e-8):
        raise ValueError('轴系与本次 9 点极值或有向基准不一致')
    delta = [a-b for a,b in zip(seed,origin)]
    return dict(support_residuals_mm=residuals, nine_y_mm=dot(delta,y), nine_z_mm=dot(delta,z),
                bottom_region='not_evaluated', vehicle_orientation='not_evaluated')


def create(doc, parameters):
    """创建辅助线、两线平面、两次求交及原生轴系；不打开、保存或关闭文档。"""
    positive_y, positive_z = validate(parameters)
    part = doc.Part
    if any(part.HybridBodies.Item(i).Name == CONTAINER for i in range(1, part.HybridBodies.Count + 1)):
        raise ValueError('Associative origin already exists; update parents or use a fresh run copy')
    if any(part.AxisSystems.Item(i).Name == AXIS for i in range(1, part.AxisSystems.Count + 1)):
        raise ValueError('Associative axis already exists')
    supports = {role: resolve_object(part, parameters[role + '_path'])
                for role in ('symmetry', 'column', 'seed', 'bottom')}
    reference = part.CreateReferenceFromObject
    factory = part.HybridShapeFactory
    spa = doc.GetWorkbench('SPAWorkbench')
    plane_values = _values(spa.GetMeasurable(reference(supports['symmetry'])), 'GetPlane', 9)
    x, y = plane_values[3:6], plane_values[6:9]
    normal = unit([x[1]*y[2]-x[2]*y[1], x[2]*y[0]-x[0]*y[2], x[0]*y[1]-x[1]*y[0]])
    column_direction = unit(_values(spa.GetMeasurable(reference(supports['column'])), 'GetDirection', 3))
    if abs(dot(normal, column_direction)) > 1e-8:
        raise ValueError('Column direction must be parallel to symmetry plane')
    if abs(dot(normal, positive_y)) < 1e-8 or (positive_z is not None and abs(dot(column_direction, positive_z)) < 1e-8):
        raise ValueError('Orientation references do not select an axis sense')

    support = part.HybridBodies.Add()
    support.Name = CONTAINER
    direction = factory.AddNewDirection(reference(supports['symmetry']))
    begin, end = parameters['line_limits_mm']
    line = factory.AddNewLinePtDir(reference(supports['seed']), direction, float(begin), float(end), False)
    line.Name = 'SeedNormal'
    support.AppendHybridShape(line)
    part.UpdateObject(line)
    if abs(line.BeginOffset.Value-begin) > 1e-6 or abs(line.EndOffset.Value-end) > 1e-6:
        raise ValueError('Native line limits do not match requested values')
    plane = factory.AddNewPlane2Lines(reference(line), reference(supports['column']))
    plane.ForbidNonCoplanarLines = not parameters['allow_non_coplanar']
    plane.Name = 'AuxiliaryPlane'
    support.AppendHybridShape(plane)
    part.UpdateObject(plane)
    crossing = factory.AddNewIntersection(reference(plane), reference(supports['symmetry']))
    crossing.ExtrapolateMode = False
    crossing.IntersectMode = False
    crossing.Name = 'OriginLine'
    support.AppendHybridShape(crossing)
    part.UpdateObject(crossing)
    origin = factory.AddNewIntersection(reference(crossing), reference(supports['bottom']))
    origin.ExtrapolateMode = False
    origin.IntersectMode = False
    origin.Name = 'OriginPoint'
    support.AppendHybridShape(origin)
    part.UpdateObject(origin)
    point = _unique_point(doc, origin)
    if positive_z is None:
        positive_z = local_senses(point,parameters['nine_seed_mm'],positive_y,column_direction)

    axis = part.AxisSystems.Add()
    axis.Name = AXIS
    axis.Type = 0
    axis.OriginType = 0
    axis.OriginPoint = reference(origin)
    axis.XAxisType = 0
    axis.YAxisType = 0 if dot(normal, positive_y) > 0 else 2
    axis.YAxisDirection = reference(supports['symmetry'])
    axis.ZAxisType = 0 if dot(column_direction, positive_z) > 0 else 2
    axis.ZAxisDirection = reference(supports['column'])
    # X未指定，让原生轴系根据两条关联方向计算右手正交方向。
    part.Update()
    return measure(doc, parameters)


def measure(doc, parameters):
    """读回原点、右手轴系及支撑引用；不把请求参数当成测量结果。"""
    positive_y, positive_z = validate(parameters)
    part = doc.Part
    support = resolve_object(part, [{'collection': 'HybridBodies', 'name': CONTAINER}])
    axis = resolve_object(part, [{'collection': 'AxisSystems', 'name': AXIS}])
    origin = _unique_point(doc, support.HybridShapes.Item('OriginPoint'))
    if axis.OriginType != 0 or axis.YAxisType not in (0, 2) or axis.ZAxisType not in (0, 2):
        raise ValueError('Axis origin and directions must retain geometric references')
    axis_origin = vector(_values(axis, 'GetOrigin', 3))
    x, y, z = [unit(_values(axis, method, 3)) for method in ('GetXAxis', 'GetYAxis', 'GetZAxis')]
    cross = [x[1]*y[2]-x[2]*y[1], x[2]*y[0]-x[0]*y[2], x[0]*y[1]-x[1]*y[0]]
    origin_error = math.dist(origin, axis_origin)
    orthogonality = max(abs(dot(x, y)), abs(dot(y, z)), abs(dot(z, x)), math.dist(cross, z))
    if origin_error > 1e-6 or orthogonality > 1e-8:
        raise ValueError('Associative axis disagrees with origin or right-handed orthogonal frame')
    details = {}
    if positive_z is None:
        details['local_basis'] = _origin_evidence(doc,parameters,support,origin,y,z)
    elif dot(y, positive_y) <= 0 or dot(z, positive_z) <= 0:
        raise ValueError('Associative axis direction does not match explicit orientation')
    line = support.HybridShapes.Item('SeedNormal')
    limits = [float(line.BeginOffset.Value),float(line.EndOffset.Value)]
    if not all(math.isfinite(v) for v in limits):
        raise ValueError('Invalid native seed normal limits')
    return {**details,'line_limits_mm':limits, 'origin_mm': origin, 'x': x, 'y': y, 'z': z,
            'origin_error_mm': origin_error, 'orthogonality_error': orthogonality,
            'up_to_date': int(part.IsUpToDate(axis)),
            'origin_reference': axis.OriginPoint.DisplayName,
            'y_reference': axis.YAxisDirection.DisplayName, 'z_reference': axis.ZAxisDirection.DisplayName,
            'origin_type': axis.OriginType, 'x_type': axis.XAxisType,
            'y_type': axis.YAxisType, 'z_type': axis.ZAxisType}


def observe_middle_height(doc, parameters, basis):
    """只在重开校验完成的自有文档中临时求 A 面最高点，调用方随后关闭且不保存。"""
    try:
        part = doc.Part
        surface = resolve_object(part, parameters['bottom_path'])
        axis = unit(basis['z'])
        factory = part.HybridShapeFactory
        top = factory.AddNewExtremum(part.CreateReferenceFromObject(surface),
                                     factory.AddNewDirectionByCoord(*axis), 1)
        part.HybridBodies.Add().AppendHybridShape(top)
        part.UpdateObject(top)
        heights = [dot([p-o for p,o in zip(point,basis['origin_mm'],strict=True)],axis)
                   for point,_ in _point_candidates(doc,top)]
        if not heights or not all(map(math.isfinite, heights)) or max(heights)<=0:
            raise ValueError('未取得有效的 A 面最高点')
        return dict(status='measured', height_mm=max(heights), projections_mm=heights)
    except Exception as exc:
        return dict(status='not_executed', reason=type(exc).__name__+': '+str(exc))


def verify_reopened(operation, before, after, parameters):
    """复核同一特征在保存重开前后的实测结果。"""
    if operation == 'native_reference_distance':
        points = ('surface_point_mm','plane_point_mm')
        if 'search_outward' in parameters:
            for key in ('extremum_type','reverse_offset'):
                if before['search_direction'][key] != after['search_direction'][key]:
                    raise ValueError('辅助面或极值方向重开后变化')
        scalars = ('offset_mm','minimum_distance_mm','line_length_mm')
        if abs(after['offset_mm']-parameters['offset_mm']) > 1e-6:
            raise ValueError('重开后辅助面偏置与请求不一致')
    elif operation == 'native_datum':
        points = ('origin_mm','x','y','z')
        scalars = ()
        if math.dist(after['line_limits_mm'],parameters['line_limits_mm']) > 1e-6:
            raise ValueError('重开后法线范围与请求不一致')
    else:
        raise ValueError('Unknown datum operation')
    errors = [math.dist(vector(before[k]),vector(after[k])) for k in points]
    errors.extend(abs(before[k]-after[k]) for k in scalars)
    if after['up_to_date'] != 1 or any(not math.isfinite(e) or e>1e-6 for e in errors):
        raise ValueError('基准保存重开前后的实测结果不一致')


def validate_reference_distance(parameters):
    """限定外侧平面与曲面的距离参考分支；不代替任意两曲面的间隙算法。"""
    expected = {'plane_path', 'surface_path', 'offset_mm', 'reverse_offset', 'extremum_type'}
    if 'search_outward' in parameters:
        unit(parameters['search_outward'])
        expected = {'plane_path','surface_path','offset_mm','search_outward'}
    if set(parameters) != expected:
        raise ValueError('Reference distance requires exactly: ' + ', '.join(sorted(expected)))
    for name in ('offset_mm',):
        value = parameters[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError(name + ' must be positive finite millimetres')
    if 'search_outward' in parameters:
        return
    if type(parameters['reverse_offset']) is not bool:
        raise ValueError('Offset orientation must be explicit boolean')
    if type(parameters['extremum_type']) is not int or parameters['extremum_type'] not in (0, 1):
        raise ValueError('Extremum type must be explicit 0 (minimum) or 1 (maximum)')


def extremum_for(direction, outward):
    alignment = dot(unit(direction), unit(outward))
    if abs(abs(alignment)-1) > 1e-8:
        raise ValueError('搜索方向与对称面法向不平行')
    return int(alignment > 0)


def _direction_vector(direction):
    return unit([direction._oleobj_.Invoke(direction._oleobj_.GetIDsOfNames('Get'+axis+'Val'),
                                          0,1,1) for axis in 'XYZ'])


def _projection(point, origin, outward):
    return dot([a-b for a,b in zip(vector(point),vector(origin))],unit(outward))


def verify_search_side(origin, outward, offset_mm, surface, projection, gap):
    radius = _projection(surface,origin,outward)
    distance = _projection(projection,origin,outward)
    if (not math.isfinite(gap) or gap <= 1e-6 or radius <= 1e-6
            or abs(distance-offset_mm)>1e-5 or abs(distance-radius-gap)>1e-5):
        raise ValueError('极值、投影和辅助面未同时位于选定的 9 点外侧')
    return radius


def create_reference_distance(doc, parameters):
    """0027/0029：原生偏置面→曲面极值点→正投影→关联距离线。

原件的测量对象未证明是相同构造表达；本方法以独立最小距离测量核对等效性。
从多个极值中关联提取唯一全局最近点；并列最近点、穿面或域外投影仍拒绝。
"""
    validate_reference_distance(parameters)
    part = doc.Part
    name = 'B10_ReferenceDistance'
    if any(part.HybridBodies.Item(i).Name == name for i in range(1, part.HybridBodies.Count + 1)):
        raise ValueError('Reference distance already exists')
    plane = resolve_object(part, parameters['plane_path'])
    surface = resolve_object(part, parameters['surface_path'])
    reference = part.CreateReferenceFromObject
    spa = doc.GetWorkbench('SPAWorkbench')
    base = _values(spa.GetMeasurable(reference(plane)), 'GetPlane', 9)
    outward = parameters.get('search_outward')
    factory = part.HybridShapeFactory
    support = part.HybridBodies.Add()
    support.Name = name
    # 本机官方IDL明确iPrecision已不参与计算，因此不暴露为可调参数。
    reverse = (parameters['reverse_offset'] if outward is None else
               not extremum_for(_direction_vector(factory.AddNewDirection(reference(plane))),outward))
    offset = factory.AddNewOffset(reference(plane), float(parameters['offset_mm']), reverse, 0.0)
    offset.Name = 'ReferenceOffset'
    support.AppendHybridShape(offset)
    part.UpdateObject(offset)
    if abs(offset.OffsetValue.Value-parameters['offset_mm']) > 1e-6:
        raise ValueError('Native surface offset does not match requested value')
    if outward is not None:
        def signed_offset():
            point = _values(spa.GetMeasurable(reference(offset)), 'GetPlane', 9)[:3]
            return _projection(point,base[:3],outward)
        if signed_offset() < 0:
            offset.OffsetDirection = not bool(offset.OffsetDirection)
            part.UpdateObject(offset)
        if abs(signed_offset()-parameters['offset_mm']) > 1e-5:
            raise ValueError('辅助面未落在 9 点指定侧')
    direction = factory.AddNewDirection(reference(offset))
    kind = (parameters['extremum_type'] if outward is None else
            extremum_for(_direction_vector(direction),outward))
    extremum = factory.AddNewExtremum(reference(surface), direction, kind)
    extremum.Name = 'SurfaceExtremum'
    support.AppendHybridShape(extremum)
    part.UpdateObject(extremum)
    plane_measure = spa.GetMeasurable(reference(offset))
    minimum = float(plane_measure.GetMinimumDistance(reference(surface)))
    if not math.isfinite(minimum) or minimum <= 1e-6:
        raise ValueError('Reference plane must be separated from the surface')
    nearest = factory.AddNewExtract(_minimum_candidate(doc, extremum, plane_measure, minimum))
    nearest.PropagationType = 3
    nearest.ComplementaryExtract = False
    nearest.IsFederated = False
    nearest.Name = 'ClosestSurfacePoint'
    support.AppendHybridShape(nearest)
    part.UpdateObject(nearest)
    _unique_point(doc, nearest, 'Closest surface point')
    projected = factory.AddNewProject(reference(nearest), reference(offset))
    projected.Normal = True
    projected.Name = 'PlaneProjection'
    support.AppendHybridShape(projected)
    part.UpdateObject(projected)
    _unique_point(doc, projected, 'Plane projection')
    line = factory.AddNewLinePtPt(reference(nearest), reference(projected))
    line.Name = 'MinimumDistanceLine'
    support.AppendHybridShape(line)
    part.Update()
    return measure_reference_distance(doc, parameters)


def measure_reference_distance(doc, parameters):
    """对照实际SPA最短距离；选错极值侧不能作为测量通过。"""
    validate_reference_distance(parameters)
    part = doc.Part
    support = resolve_object(part, [{'collection': 'HybridBodies', 'name': 'B10_ReferenceDistance'}])
    shapes = support.HybridShapes
    reference = part.CreateReferenceFromObject
    surface = resolve_object(part, parameters['surface_path'])
    spa = doc.GetWorkbench('SPAWorkbench')
    offset = shapes.Item('ReferenceOffset')
    plane_measure = spa.GetMeasurable(reference(offset))
    surface_measure = spa.GetMeasurable(reference(surface))
    actual = float(plane_measure.GetMinimumDistance(reference(surface)))
    line = shapes.Item('MinimumDistanceLine')
    length = float(spa.GetMeasurable(reference(line)).Length)
    endpoints = [_values(spa.GetMeasurable(ref), 'GetPoint', 3) for ref in (line.PtOrigine, line.PtExtremity)]
    residuals = [abs(length-actual), abs(math.dist(*endpoints)-actual),
                 float(surface_measure.GetMinimumDistance(line.PtOrigine)),
                 float(plane_measure.GetMinimumDistance(line.PtExtremity))]
    if not all(math.isfinite(value) and value >= 0 for value in [actual, length, *residuals]):
        raise ValueError('Invalid native minimum distance')
    if actual <= 1e-6 or max(residuals) > 1e-5:
        raise ValueError('Reference line is not the minimum separation in the original support domains: '
                         f'line={length} mm, minimum={actual} mm, residual={max(residuals)} mm')
    details = {}
    if 'search_outward' in parameters:
        outward = parameters['search_outward']
        plane = resolve_object(part,parameters['plane_path'])
        origin = _values(spa.GetMeasurable(reference(plane)), 'GetPlane', 9)[:3]
        radius = verify_search_side(origin,outward,parameters['offset_mm'],*endpoints,actual)
        extremum = shapes.Item('SurfaceExtremum')
        kind = extremum_for(_direction_vector(extremum.Direction),outward)
        if kind != extremum.ExtremumType:
            raise ValueError('极值方向与 9 点选区不一致')
        details['search_direction'] = dict(outward=outward, reverse_offset=bool(offset.OffsetDirection),
                                           extremum_type=kind, radius_mm=radius)
    return {**details,'minimum_distance_mm': actual, 'line_length_mm': length, 'maximum_residual_mm': max(residuals),
            'surface_point_mm': endpoints[0], 'plane_point_mm': endpoints[1],
            'offset_mm': offset.OffsetValue.Value, 'up_to_date': int(part.IsUpToDate(line)),
            'line_parents': [line.PtOrigine.DisplayName, line.PtExtremity.DisplayName]}
