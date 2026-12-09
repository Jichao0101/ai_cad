"""12/6点真实样件轮廓：约束定义固定，宽度显式可变，不管理文档生命周期。"""
import json
import math
from importlib.resources import files

from .section_profile import _coordinates


def _specification(clock):
    if clock not in ('12', '6'):
        raise ValueError('Section clock must be 12 or 6')
    return json.loads(files(__package__).joinpath('section_pair_profiles.json').read_text(encoding='utf-8'))['profiles'][clock]


def create(document, clock, width_mm):
    """消费已有定位投影/偏置草图，建立共享端点的闭合轮廓和原驱动约束。"""
    validate({'clock':clock,'width_mm':width_mm})
    spec = _specification(clock)
    part = document.Part
    container = part.HybridBodies.Item('B30_Section'+clock)
    sketch = container.HybridSketches.Item('Section'+clock+'Offsets')
    if sketch.Constraints.Count:
        raise ValueError('Profile already has constraints; do not replay')
    # 原12点只读距离使用样条15的起点；新端点随本运行源曲线关联更新。
    endpoint = None
    if clock == '12':
        source = part.HybridBodies.Item('B30_SectionSources').HybridShapes.Item('Section12Source2')
        endpoint = part.HybridShapeFactory.AddNewPointOnCurveFromPercent(part.CreateReferenceFromObject(source), 0.0, False)
        endpoint.Name = 'Section12ReferenceEndpoint'
        container.AppendHybridShape(endpoint)
        part.UpdateObject(endpoint)
    drawing = sketch.OpenEdition()
    prefix = 'Profile'+clock+'_'
    try:
        for i in range(2, sketch.GeometricElements.Count+1):
            sketch.GeometricElements.Item(i).Construction = True
        objects = {'横向': sketch.GeometricElements.Item(1).HorizontalReference,
                   '纵向': sketch.GeometricElements.Item(1).VerticalReference}
        if endpoint is not None:
            point = drawing.CreateProjection(part.CreateReferenceFromObject(endpoint))
            point.Construction = True
            point.Name = prefix+'ReferenceEndpoint'
            objects['点.39'] = point
        for name, coordinates in spec['points'].items():
            point = drawing.CreatePoint(*coordinates)
            point.Name = prefix+name
            objects[name] = point
        for definition in spec['lines']:
            line = drawing.CreateLine(*spec['points'][definition['start']], *spec['points'][definition['end']])
            line.StartPoint, line.EndPoint = objects[definition['start']], objects[definition['end']]
            line.Construction = definition['construction']
            line.Name = prefix+definition['name']
            objects[definition['name']] = line
        definitions = list(spec['constraints'])
        if 'reference_measurement' in spec:
            definitions.append(spec['reference_measurement'])
        for definition in definitions:
            refs = [part.CreateReferenceFromObject(objects[name]) for name in definition['refs']]
            factory = {1: sketch.Constraints.AddMonoEltCst, 2: sketch.Constraints.AddBiEltCst,
                       3: sketch.Constraints.AddTriEltCst}[len(refs)]
            constraint = factory(definition['type'], *refs)
            constraint.Name = definition['name']
            constraint.Mode = definition['mode']
            for key in ('Orientation', 'Side', 'AngleSector'):
                if key in definition:
                    setattr(constraint, key, definition[key])
            if definition['mode'] == 0 and 'dimension' in definition:
                constraint.Dimension.Value = width_mm if definition['name'] == spec['width_constraint'] else definition['dimension']
    finally:
        sketch.CloseEdition()
    part.UpdateObject(sketch)
    # 分批加约束可能选择另一解支。完成约束后重设原件求解初值，再由尺寸求解；不加固定约束。
    sketch.OpenEdition()
    try:
        for name, coordinates in spec['points'].items():
            sketch.GeometricElements.Item(prefix+name).SetData(*coordinates)
    finally:
        sketch.CloseEdition()
    part.UpdateObject(sketch)
    return measure(document, clock)


def validate(parameters):
    if set(parameters) != {'clock','width_mm'} or parameters['clock'] not in ('12','6'):
        raise ValueError('Section profile requires clock and width_mm')
    value = parameters['width_mm']
    if type(value) not in (int,float) or not math.isfinite(value) or value <= 0:
        raise ValueError('Width must be positive finite millimetres')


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


def measure(document, clock):
    """读回闭合环、实际宽度和约束；面积不是包覆间隙或DS通过判据。"""
    spec = _specification(clock)
    part = document.Part
    sketch = part.HybridBodies.Item('B30_Section'+clock).HybridSketches.Item('Section'+clock+'Offsets')
    count = len(spec['constraints']) + int('reference_measurement' in spec)
    statuses = [sketch.Constraints.Item(i).Status for i in range(1, sketch.Constraints.Count+1)]
    if len(statuses) != count or any(status != 0 for status in statuses):
        raise ValueError('Section constraints not satisfied: '+str(statuses))
    prefix = 'Profile'+clock+'_'
    points = {name: _coordinates(sketch.GeometricElements.Item(prefix+name)) for name in spec['points']}
    vertices = [points[name] for name in spec['cycle_points']]
    residual = 0.0
    for definition in spec['lines']:
        if definition['construction']:
            continue
        line = sketch.GeometricElements.Item(prefix+definition['name'])
        residual = max(residual, math.dist(_coordinates(line.StartPoint), points[definition['start']]),
                       math.dist(_coordinates(line.EndPoint), points[definition['end']]))
    width = math.dist(*(points[name] for name in spec['width_points']))
    expected = sketch.Constraints.Item(spec['width_constraint']).Dimension.Value
    area = _polygon_area(vertices)
    if (not all(math.isfinite(v) for p in vertices for v in p) or residual > 1e-7
            or abs(width-expected)>1e-7 or area<=0 or not part.IsUpToDate(sketch)):
        raise ValueError('Invalid closed profile or width')
    result = {'constraint_count': count, 'width_mm': width, 'area_mm2': area,
              'closed_max_error_mm': residual, 'vertices_mm': vertices, 'up_to_date': 1}
    if 'reference_measurement' in spec:
        constraint = sketch.Constraints.Item(spec['reference_measurement']['name'])
        if constraint.Mode != 1:
            raise ValueError('Reference distance must remain measured, not driving')
        result['reference_distance_mm'] = constraint.Dimension.Value
    if clock == '12':
        result['q04_profile_measurement'] = measure_wrap_clearance(document, sketch, spec)
    return result


def measure_wrap_clearance(document, sketch, spec):
    """测量最终轮廓各边到五条A面截线的距离；无向距离不直接判定包覆合格。"""
    records = []
    edges = [line for line in spec['lines'] if not line['construction']]
    for index in range(1, 6):
        row = {'source': 'Section12Source'+str(index), 'edges': []}
        try:
            part = document.Part
            source = part.HybridBodies.Item('B30_SectionSources').HybridShapes.Item(row['source'])
            reference = part.CreateReferenceFromObject(source)
            spa = document.GetWorkbench('SPAWorkbench')
            for line in edges:
                edge = {'name': 'Profile12_'+line['name']}
                try:
                    feature = sketch.GeometricElements.Item(edge['name'])
                    if feature.Construction:
                        raise ValueError('Final profile edge became construction geometry')
                    measured = spa.GetMeasurable(part.CreateReferenceFromObject(feature))
                    distance = float(measured.GetMinimumDistance(reference))
                    if not math.isfinite(distance) or distance < 0:
                        raise ValueError('Invalid final-profile distance')
                    edge.update(status='measured', minimum_distance_mm=distance)
                except Exception as error:
                    edge.update(status='not_executed', reason=type(error).__name__+': '+str(error))
                row['edges'].append(edge)
            complete = bool(edges) and all(edge['status'] == 'measured' for edge in row['edges'])
            row.update(status='measured' if complete else 'not_executed',
                       minimum_distance_mm=min(edge['minimum_distance_mm'] for edge in row['edges']) if complete else None)
        except Exception as error:
            row.update(status='not_executed', minimum_distance_mm=None, reason=type(error).__name__+': '+str(error))
        records.append(row)
    complete = all(row['status'] == 'measured' for row in records)
    return {'status': 'measured' if complete else 'not_executed', 'curves': records,
            'minimum_distance_mm': min(row['minimum_distance_mm'] for row in records) if complete else None,
            'source_cells': 'H42,L42,V42,W42',
            'scope': 'unsigned minimum distance between final closed profile and five supplied section curves; '
                     'not inward containment, layer thickness or whole-rim clearance',
            'criterion_status': 'not_defined_for_final_profile_distance'}
