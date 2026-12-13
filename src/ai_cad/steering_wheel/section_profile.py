"""样件9点约束轮廓；坐标只初始化求解器，关联和尺寸由原生约束维持。"""
import json
import math
from importlib.resources import files

from . import section_offset, section_placement
from .inputs import resolve_object


def validate(parameters):
    if set(parameters)-{'center_uv_mm'} != {'surface_path', 'width_mm'}:
        raise ValueError('Section profile requires surface_path and width_mm')
    width = parameters['width_mm']
    if type(width) not in (int, float) or not math.isfinite(width) or width <= 0:
        raise ValueError('Section width must be positive finite millimetres')


def build(document, parameters):
    """登记工序的窄入口；样件约束定义由代码版本管理，不接收任意约束脚本。"""
    validate(parameters)
    specification = json.loads(files(__package__).joinpath('section9_profile.json').read_text(encoding='utf-8'))
    if 'center_uv_mm' in parameters:
        specification = section_placement.position_spec(specification,'9',parameters['center_uv_mm'])
    return create(document, parameters['surface_path'], specification, parameters['width_mm'])


def create(document, surface_path, specification, width_mm=None):
    """向已定位的9点偏置草图补充A面交线、闭合轮廓及25项样件约束。"""
    part = document.Part
    sketch = part.HybridBodies.Item(section_offset.CONTAINER).HybridSketches.Item(section_offset.SKETCH)
    if sketch.Constraints.Count:
        raise ValueError('Section sketch already has constraints; do not replay')
    surface = resolve_object(part, surface_path)
    drawing = sketch.OpenEdition()
    try:
        intersection = drawing.CreateIntersection(part.CreateReferenceFromObject(surface))
        intersection.Construction = True
        intersection.Name = 'Section9SourceIntersection'
        # 当前偏置先于交线建立，按已有曲线名取得其对象，保持其辅助几何身份。
        sketch.GeometricElements.Item('标记.1').Construction = True
        objects = {'标记.1': intersection,
                   '横向': sketch.GeometricElements.Item(1).HorizontalReference,
                   '纵向': sketch.GeometricElements.Item(1).VerticalReference}
        for name, coordinates in specification['points'].items():
            point = drawing.CreatePoint(*coordinates)
            point.Name = 'Section9_' + name
            objects[name] = point
        for spec in specification['lines']:
            a, b = specification['points'][spec['start']], specification['points'][spec['end']]
            line = drawing.CreateLine(*a, *b)
            line.StartPoint, line.EndPoint = objects[spec['start']], objects[spec['end']]
            line.Construction = spec['construction']
            line.Name = 'Section9_' + spec['name']
            objects[spec['name']] = line
        constraints = sketch.Constraints
        for spec in specification['constraints']:
            refs = [part.CreateReferenceFromObject(objects[name]) for name in spec['refs']]
            factory = {1: constraints.AddMonoEltCst, 2: constraints.AddBiEltCst,
                       3: constraints.AddTriEltCst}[len(refs)]
            constraint = factory(spec['type'], *refs)
            constraint.Name = spec['name']
            constraint.Mode = spec['mode']
            for key in ('Orientation', 'Side', 'AngleSector'):
                if key in spec:
                    setattr(constraint, key, spec[key])
            # 测量尺寸只能读，不能把原件测得的距离转成驱动常量。
            if spec['mode'] == 0 and 'dimension' in spec:
                constraint.Dimension.Value = width_mm if spec['name'] == '偏移.178' and width_mm is not None else spec['dimension']
    finally:
        sketch.CloseEdition()
    part.Update()
    return measure(document)


def _coordinates(point):
    import pythoncom
    import win32com.client
    values = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0, 0.0])
    point._oleobj_.Invoke(point._oleobj_.GetIDsOfNames('GetCoordinates'), 0, 1, 0, values)
    return list(values.value)


def _polygon_area(vertices):
    """闭合但自交的环不能作为扫掠截面，鞋带面积非零也不能证明有效。"""
    if len(vertices) < 3 or not all(math.isfinite(v) for point in vertices for v in point):
        raise ValueError('Invalid polygon coordinates')
    edges = list(zip(vertices, vertices[1:]+vertices[:1]))
    if any(math.dist(a, b) <= 1e-7 for a, b in edges):
        raise ValueError('Degenerate polygon edge')
    def side(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    def contains(a, b, point):
        return abs(side(a,b,point)) <= 1e-9 and all(min(a[k],b[k])-1e-7 <= point[k] <= max(a[k],b[k])+1e-7 for k in (0,1))
    for i, (a,b) in enumerate(edges):
        for j in range(i+1,len(edges)):
            if j == i+1 or (i == 0 and j == len(edges)-1):
                continue
            c,d = edges[j]
            if (side(a,b,c)*side(a,b,d) < 0 and side(c,d,a)*side(c,d,b) < 0
                    or contains(a,b,c) or contains(a,b,d) or contains(c,d,a) or contains(c,d,b)):
                raise ValueError('Self-intersecting section profile')
    area = abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in edges))/2
    if area <= 1e-9:
        raise ValueError('Degenerate polygon area')
    return area


def _polygon_measurement(vertices):
    """完整坐标的几何失败进入检查链；缺测仍由调用方按技术异常处理。"""
    if len(vertices) < 3 or any(len(point) != 2 for point in vertices) or not all(
            math.isfinite(value) for point in vertices for value in point):
        raise ValueError('Invalid polygon coordinates')
    try:
        area = _polygon_area(vertices)
    except ValueError as error:
        return {'profile_geometry_valid': 0, 'profile_geometry_reason': str(error)}
    return {'profile_geometry_valid': 1, 'area_mm2': area}


def measure(document):
    """核对约束、端点闭合和实际轮廓尺寸；面积为平面多边形面积，不是DS评价。"""
    part = document.Part
    sketch = part.HybridBodies.Item(section_offset.CONTAINER).HybridSketches.Item(section_offset.SKETCH)
    statuses = [sketch.Constraints.Item(i).Status for i in range(1, sketch.Constraints.Count+1)]
    if len(statuses) != 25 or any(status != 0 for status in statuses):
        raise ValueError('Section constraints not satisfied: ' + str(statuses))
    lines = [sketch.GeometricElements.Item('Section9_直线.' + str(i)) for i in range(4, 14)]
    vertices = [_coordinates(line.StartPoint) for line in lines]
    endpoints = [_coordinates(line.EndPoint) for line in lines]
    if not all(math.isfinite(v) for point in vertices+endpoints for v in point):
        raise ValueError('Nonfinite section coordinates')
    closure = max(math.dist(point, vertices[(i+1)%len(lines)])
                  for i, point in enumerate(endpoints))
    width = math.dist(vertices[0], vertices[3])
    expected = sketch.Constraints.Item('偏移.178').Dimension.Value
    if not all(math.isfinite(value) for value in (closure, width, expected)):
        raise ValueError('Nonfinite section measurement')
    if closure > 1e-7 or abs(width-expected) > 1e-7 or not part.IsUpToDate(sketch):
        raise ValueError('Invalid closed section geometry or width readback')
    reference = sketch.Constraints.Item('偏移.168')
    if reference.Mode != 1 or not math.isfinite(reference.Dimension.Value):
        raise ValueError('偏移.168 必须保留为有效的参考测量')
    specification = json.loads(files(__package__).joinpath('section9_profile.json').read_text(encoding='utf-8'))
    return {'center_uv_mm':section_placement.read_position(sketch,'9',specification,'Section9_'),
            'reference_distance_mm':reference.Dimension.Value,
            'constraint_count': len(statuses), 'closed_max_error_mm': closure,
            'width_mm': width, 'vertices_mm': vertices, 'up_to_date': 1,
            **_polygon_measurement(vertices)}


def verify_reopened(before, after, width_mm):
    """逐点核对解支。稳定复现的自交仍由几何检查判失败，允许改参。"""
    if (before['constraint_count']!=after['constraint_count']
            or before['profile_geometry_valid']!=after['profile_geometry_valid']
            or not math.isclose(after['width_mm'],width_mm,rel_tol=0,abs_tol=1e-7)):
        raise ValueError('截面重开后约束、轮廓状态或驱动宽度改变')
    for key in ('area_mm2','reference_distance_mm'):
        if key in before or key in after:
            if (key not in before or key not in after or not math.isfinite(after[key])
                    or not math.isclose(before[key],after[key],rel_tol=0,abs_tol=1e-5)):
                raise ValueError('截面重开后测量不一致：'+key)
    a,b = before['vertices_mm'],after['vertices_mm']
    if (len(a)!=10 or len(b)!=10 or any(len(x)!=2 or len(y)!=2 or not (math.dist(x,y) <= 1e-5)
                                       for x,y in zip(a,b))):
        raise ValueError('截面重开后有序顶点改变')
