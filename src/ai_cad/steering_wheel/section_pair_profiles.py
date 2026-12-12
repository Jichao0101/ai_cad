"""12/6点真实样件轮廓：约束定义固定，宽度显式可变，不管理文档生命周期。"""
import json
import math
from importlib.resources import files

from .section_profile import _coordinates, _polygon_measurement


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



def measure(document, clock, *, include_clearance=True):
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
        start, end = _coordinates(line.StartPoint), _coordinates(line.EndPoint)
        if not all(math.isfinite(value) for point in (start, end) for value in point):
            raise ValueError('Nonfinite section endpoints')
        residual = max(residual, math.dist(start, points[definition['start']]),
                       math.dist(end, points[definition['end']]))
    width = math.dist(*(points[name] for name in spec['width_points']))
    expected = sketch.Constraints.Item(spec['width_constraint']).Dimension.Value
    if (not all(math.isfinite(v) for p in vertices for v in p) or residual > 1e-7
            or not all(math.isfinite(v) for v in (residual, width, expected))
            or abs(width-expected)>1e-7 or not part.IsUpToDate(sketch)):
        raise ValueError('Invalid closed profile or width')
    result = {'constraint_count': count, 'width_mm': width, **_polygon_measurement(vertices),
              'closed_max_error_mm': residual, 'vertices_mm': vertices, 'up_to_date': 1}
    if 'reference_measurement' in spec:
        constraint = sketch.Constraints.Item(spec['reference_measurement']['name'])
        if constraint.Mode != 1:
            raise ValueError('Reference distance must remain measured, not driving')
        result['reference_distance_mm'] = constraint.Dimension.Value
    if include_clearance and result['profile_geometry_valid']:
        key = {'12': 'q04_profile_measurement', '6': 'q05_profile_measurement'}[clock]
        result[key] = measure_wrap_clearance(document, sketch, spec, clock)
    return result


def measure_wrap_clearance(document, sketch, spec, clock):
    """测量最终轮廓各边到五条A面截线的距离；无向距离不直接判定包覆合格。"""
    records = []
    edges = [line for line in spec['lines'] if not line['construction']]
    for index in range(1, 6):
        row = {'source': f'Section{clock}Source{index}', 'edges': []}
        try:
            part = document.Part
            source = part.HybridBodies.Item('B30_SectionSources').HybridShapes.Item(row['source'])
            reference = part.CreateReferenceFromObject(source)
            spa = document.GetWorkbench('SPAWorkbench')
            for line in edges:
                edge = {'name': f'Profile{clock}_'+line['name']}
                try:
                    feature = sketch.GeometricElements.Item(edge['name'])
                    if feature.Construction:
                        raise ValueError('Final profile edge became construction geometry')
                    measured = spa.GetMeasurable(part.CreateReferenceFromObject(feature))
                    distance = measured.GetMinimumDistance(reference)
                    if type(distance) not in (int, float):
                        raise ValueError('Missing numeric final-profile distance')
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
            'clock': clock, 'source_cells': {'12': 'H42,L42,V42,W42', '6': 'H44,L44,W44'}[clock],
            'scope': 'unsigned minimum distance between final closed profile and five supplied section curves; '
                     'not inward containment, layer thickness or whole-rim clearance',
            'criterion_status': 'not_defined_for_final_profile_distance'}
