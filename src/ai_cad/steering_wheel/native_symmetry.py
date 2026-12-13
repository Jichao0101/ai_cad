"""B10关联对称基准：知识树0021–0026，使用四个点及管柱线的原生引用。

调用者拥有运行副本和COM会话；本模块不打开/保存文档、不管理运行状态。
技术一致性沿用symmetry_points的1e-6 mm标准，不代表整张CAS的DS对称公差。
"""
import math

from . import symmetry_points
from .datum import dot, unit, vector
from .inputs import resolve_object


CONTAINER = 'B10_AssociativeSymmetry'


def _array(measurable, method, count):
    """读取SPA数组；固定在调用线程内，不返回COM对象给执行器。"""
    import pythoncom
    import win32com.client
    values = win32com.client.VARIANT(
        pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0] * count)
    measurable._oleobj_.Invoke(measurable._oleobj_.GetIDsOfNames(method), 0, 1, 0, values)
    result = list(values.value)
    if not all(math.isfinite(value) for value in result):
        raise ValueError('Non-finite CAD measurement: ' + method)
    return result


def column_direction(measurable):
    return _array(measurable, 'GetDirection', 3)


def _check_column(measurable, geometry):
    samples = _array(measurable, 'GetPointsOnCurve', 9)
    check_column_geometry(samples, column_direction(measurable), geometry)


def check_column_geometry(samples, direction, geometry):
    """选边预览和正式构造共用管柱与对称面的位置、方向及退化判据。"""
    direction = unit(direction)
    distance = abs(dot([a-b for a, b in zip(samples[:3], geometry['point_mm'])], geometry['normal']))
    if distance > 1e-6 or abs(dot(direction, geometry['normal'])) > 1e-8:
        raise ValueError('Column axis must lie in the symmetry plane')
    first, second = geometry['midpoints_mm']
    center_direction = unit([b-a for a, b in zip(first, second)])
    delta = [a-b for a, b in zip(samples[:3], first)]
    along = dot(delta, center_direction)
    separation = math.sqrt(sum((value-along*axis)**2 for value, axis in zip(delta, center_direction)))
    if abs(dot(direction, center_direction)) > 1-1e-8 and separation < 1e-6:
        raise ValueError('Coincident center and column lines do not define a unique plane')


def create(doc, point_pairs, column_path, positive_normal):
    """构建六个关联特征；输入必须为同Part内两对点及唯一管柱线的对象路径。"""
    if len(point_pairs) != 2 or any(len(pair) != 2 for pair in point_pairs):
        raise ValueError('Symmetry requires exactly two point pairs')
    part = doc.Part
    if any(part.HybridBodies.Item(i).Name == CONTAINER for i in range(1, part.HybridBodies.Count + 1)):
        raise ValueError('Associative symmetry already exists; update its parents or use a fresh run copy')
    pairs = [[resolve_object(part, path) for path in pair] for pair in point_pairs]
    column = resolve_object(part, column_path)
    reference = part.CreateReferenceFromObject
    spa = doc.GetWorkbench('SPAWorkbench')
    coordinates = [[_array(spa.GetMeasurable(reference(point)), 'GetPoint', 3)
                    for point in pair] for pair in pairs]
    geometry = symmetry_points.solve(coordinates, positive_normal)
    _check_column(spa.GetMeasurable(reference(column)), geometry)

    support = part.HybridBodies.Add()
    support.Name = CONTAINER
    factory = part.HybridShapeFactory
    midpoints = []
    for index, pair in enumerate(pairs, 1):
        line = factory.AddNewLinePtPt(reference(pair[0]), reference(pair[1]))
        line.Name = 'PairLine' + str(index)
        support.AppendHybridShape(line)
        part.UpdateObject(line)
        midpoint = factory.AddNewPointOnCurveFromPercent(reference(line), 0.5, False)
        midpoint.Name = 'Midpoint' + str(index)
        support.AppendHybridShape(midpoint)
        part.UpdateObject(midpoint)
        midpoints.append(midpoint)
    center_line = factory.AddNewLinePtPt(reference(midpoints[0]), reference(midpoints[1]))
    center_line.Name = 'MidpointLine'
    support.AppendHybridShape(center_line)
    part.UpdateObject(center_line)
    # 原Part为Plane2Lines，父项是中点连线和管柱线；不改成无关联平面方程。
    plane = factory.AddNewPlane2Lines(reference(center_line), reference(column))
    plane.ForbidNonCoplanarLines = True
    plane.Name = 'SymmetryPlane'
    support.AppendHybridShape(plane)
    part.Update()
    return measure(doc, positive_normal)


def measure(doc, positive_normal):
    """从实际曲线、中点、平面读回并核对；允许保存重开或父点改动后再次调用。"""
    part = doc.Part
    support = resolve_object(part, [{'collection': 'HybridBodies', 'name': CONTAINER}])
    shapes = support.HybridShapes
    spa = doc.GetWorkbench('SPAWorkbench')
    reference = part.CreateReferenceFromObject
    pairs = []
    midpoints = []
    for index in (1, 2):
        samples = _array(spa.GetMeasurable(reference(shapes.Item('PairLine' + str(index)))), 'GetPointsOnCurve', 9)
        pairs.append([samples[:3], samples[6:9]])
        midpoints.append(_array(spa.GetMeasurable(reference(shapes.Item('Midpoint' + str(index)))), 'GetPoint', 3))
    geometry = symmetry_points.solve(pairs, positive_normal)
    midpoint_error = max(math.dist(actual, expected) for actual, expected in zip(midpoints, geometry['midpoints_mm']))
    plane = shapes.Item('SymmetryPlane')
    values = _array(spa.GetMeasurable(reference(plane)), 'GetPlane', 9)
    x, y = values[3:6], values[6:9]
    normal = unit([x[1]*y[2]-x[2]*y[1], x[2]*y[0]-x[0]*y[2], x[0]*y[1]-x[1]*y[0]])
    if dot(normal, geometry['normal']) < 0:
        normal = [-v for v in normal]
    normal_error = math.dist(normal, geometry['normal'])
    plane_error = max(abs(dot([a-b for a, b in zip(point, values[:3])], normal)) for point in midpoints)
    _check_column(spa.GetMeasurable(plane.Second), geometry)
    if midpoint_error > 1e-6 or plane_error > 1e-6 or normal_error > 1e-8:
        raise ValueError('Native symmetry features disagree with their input geometry')
    return {'point_mm': midpoints[0], 'normal': normal, 'midpoints_mm': midpoints,
            'pairs_mm': pairs, 'pair_mirror_deviations_mm': geometry['pair_mirror_deviations_mm'],
            'maximum_pair_deviation_mm': geometry['maximum_pair_deviation_mm'],
            'midpoint_error_mm': midpoint_error, 'plane_error_mm': plane_error,
            'normal_error': normal_error, 'up_to_date': int(part.IsUpToDate(plane)),
            'plane_parents': [plane.First.DisplayName, plane.Second.DisplayName]}


def verify_basis(expected, actual, origin, y):
    """同一运行的点对允许曲线反向，轴系正 Y 必须保持 02 的取向。"""
    n = unit(expected['normal'])
    if not actual['up_to_date'] or not expected['up_to_date']:
        raise ValueError('02 对称基准未更新')
    errors = []
    for i in range(2):
        pair = [vector(p) for p in expected['pairs_mm'][i]]
        current = [vector(p) for p in actual['pairs_mm'][i]]
        errors.append(min(max(math.dist(a,b) for a,b in zip(pair,order,strict=True))
                          for order in (current,current[::-1])))
    offset = abs(dot([a-b for a,b in zip(vector(origin),vector(expected['point_mm']))],n))
    direction = max(math.dist(n, unit(y)),math.dist(n, unit(actual['normal'])))
    if max(errors) > 1e-6 or offset > 1e-6 or direction > 1e-8:
        raise ValueError('镜像点对、原点或轴向与本运行 02 不一致')
    return dict(pair_drift_mm=errors, origin_plane_error_mm=offset, direction_error=direction,
                maximum_pair_deviation_mm=actual['maximum_pair_deviation_mm'],
                scope='two_pairs_and_column', surface_symmetry='not_evaluated',
                platform_mirror_approval='not_evaluated')


def verify_mirror(doc, basis, stage):
    from . import rim_finish, reference_rim
    part = doc.Part
    actual = measure(doc,basis['normal'])
    plane, _, origin, y = rim_finish._plane(doc)
    result = verify_basis(basis,actual,origin,y)
    if stage == 'rim_finish':
        return result
    if stage == 'reference_baffle_assembly':
        mirror = part.Bodies.Item(reference_rim.BODY).Shapes.Item('RimXOZMirror')
    else:
        mirror = part.MainBody.Shapes.Item('使用XOZ平面镜像轮圈实体')
    if (part.IsInactive(mirror) or not part.IsUpToDate(mirror)
            or mirror.MirroringPlane.DisplayName != plane.DisplayName):
        raise ValueError('当前镜像未生效或已脱离轴系支撑面')
    return result
