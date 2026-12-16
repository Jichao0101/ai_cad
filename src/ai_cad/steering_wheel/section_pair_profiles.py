"""12/6点真实样件轮廓：约束定义固定，宽度显式可变，不管理文档生命周期。"""
import json
import math
from importlib.resources import files

from . import section_placement
from .section_profile import _coordinates, _polygon_measurement


def _specification(clock):
    if clock not in ('12', '6'):
        raise ValueError('Section clock must be 12 or 6')
    return json.loads(files(__package__).joinpath('section_pair_profiles.json').read_text(encoding='utf-8'))['profiles'][clock]


# L42/43/44 同一外形的驱动尺寸，顺序为宽、上角、高、半高、下段高、
# 两下角之一、底脚长、另一下角、顶部厚。定位与参考尺寸另取。
TEMPLATE_WIDTH_MM = 13.
_SHAPE = (TEMPLATE_WIDTH_MM,110.,11.,5.5,4.,98.,3.3,95.,3.3)
_PAIR = ('偏移.100','角度.102','偏移.104','偏移.106','偏移.107','角度.109','长度.110','角度.112','偏移.115')
_NINE = ('偏移.178','角度.188','偏移.180','偏移.182','偏移.185','角度.190','长度.186','角度.192','偏移.184')


def verify_template(clock, spec):
    names = {'9':_NINE,'12':_PAIR,'6':_PAIR}[clock]
    drivers = [(c['name'],c['dimension']) for c in spec['constraints']
               if c.get('mode')==0 and 'dimension' in c
               and c['name'] not in section_placement.dimension_names(clock)]
    if (len(drivers)!=len(names) or dict(drivers)!=dict(zip(names,_SHAPE))
            or (clock!='9' and spec['width_constraint']!=names[0])):
        raise ValueError(clock+' 点截面形状与知识树 L42–L44 模板不符')


def verify_f14(spec):
    verify_template('12',spec)


def create(document, clock, width_mm, center_uv_mm=None, reference_endpoint=0):
    """消费已有定位投影/偏置草图，建立共享端点的闭合轮廓和原驱动约束。"""
    validate({'clock':clock,'width_mm':width_mm})
    spec = _specification(clock)
    if center_uv_mm is not None:
        spec = section_placement.position_spec(spec,clock,center_uv_mm)
    part = document.Part
    container = part.HybridBodies.Item('B30_Section'+clock)
    sketch = container.HybridSketches.Item('Section'+clock+'Offsets')
    if sketch.Constraints.Count:
        raise ValueError('Profile already has constraints; do not replay')
    # 新件取实际连接本件外侧极值的端点，样件演示保留起点。
    endpoint = None
    if clock == '12':
        source = part.HybridBodies.Item('B30_SectionSources').HybridShapes.Item('Section12Source2')
        endpoint = part.HybridShapeFactory.AddNewPointOnCurveFromPercent(part.CreateReferenceFromObject(source), float(reference_endpoint), False)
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
    if 'reference_endpoint' in parameters and (parameters.get('clock')!='12'
            or type(parameters['reference_endpoint']) is not int or parameters['reference_endpoint'] not in (0,1)):
        raise ValueError('12 点参考端点应为起点或终点')
    if set(parameters)-{'center_uv_mm','reference_endpoint'} != {'clock','width_mm'} or parameters['clock'] not in ('12','6'):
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
    result = {'center_uv_mm':section_placement.read_position(sketch,clock,spec,prefix),
              'constraint_count': count, 'width_mm': width, **_polygon_measurement(vertices),
              'closed_max_error_mm': residual, 'vertices_mm': vertices, 'up_to_date': 1}
    if 'reference_measurement' in spec:
        constraint = sketch.Constraints.Item(spec['reference_measurement']['name'])
        if constraint.Mode != 1:
            raise ValueError('Reference distance must remain measured, not driving')
        result['reference_distance_mm'] = constraint.Dimension.Value
        from .rim_guides import _values
        endpoint = part.HybridBodies.Item('B30_Section12').HybridShapes.Item('Section12ReferenceEndpoint')
        spa = document.GetWorkbench('SPAWorkbench')
        result['reference_endpoint_mm'] = _values(spa.GetMeasurable(part.CreateReferenceFromObject(endpoint)),'GetPoint',3)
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


def local_profile_side(distance, first, second, frame, vertices, *, center_only=False):
    """在投影最近点处，比较偏置方向与闭合直线轮廓各顶点所在半空间。"""
    from .clearance import closest_pair
    pair = closest_pair(distance, first, second)
    tol = 1e-5
    if (distance <= tol or len(frame) != 9 or (len(vertices)!=1 if center_only else len(vertices)<3)
            or any(len(v) != 2 for v in vertices)
            or not all(math.isfinite(x) for x in frame)
            or not all(math.isfinite(x) for v in vertices for x in v)):
        raise ValueError('局部方向或截面几何无效')
    u, v = frame[3:6], frame[6:]
    def dot(a,b):
        return sum(x*y for x,y in zip(a,b,strict=True))
    if max(abs(dot(u,u)-1), abs(dot(v,v)-1), abs(dot(u,v))) > 1e-7:
        raise ValueError('截面轴系未正交归一')
    def local(point):
        d = [point[i]-frame[i] for i in range(3)]
        a,b = dot(d,u),dot(d,v)
        if math.dist(d,[a*x+b*y for x,y in zip(u,v)]) > tol:
            raise ValueError('最近点偏离轮廓平面')
        return a,b
    x,y = local(first)
    a,b = local(second)
    projections = [((px-x)*(a-x)+(py-y)*(b-y))/distance for px,py in vertices]
    lo,hi = min(projections), max(projections)
    side = 'toward' if lo > tol else 'away' if hi < -tol else 'ambiguous'
    return dict(pair, minimum_distance_mm=distance, profile_projection_range_mm=[lo,hi], side=side)


def observe_offset_sides(document, clock, profile, offsets, *, center_only=False):
    """用重开后的实际草图取点，仅解释局部偏置侧向，不改变工程判定。"""
    import pythoncom
    import win32com.client
    from . import cad_frame
    records = []
    try:
        part = document.Part
        sketch = part.HybridBodies.Item('B30_Section'+clock).HybridSketches.Item('Section'+clock+'Offsets')
        frame = cad_frame.read(sketch)
        spa = document.GetWorkbench('SPAWorkbench')
        if len(offsets)!=5 or len({r['geometry'] for r in offsets})!=5:
            raise ValueError('偏置曲线缺失或重复')
    except Exception as error:
        return dict(status='not_executed', reason=str(error), curves=[])
    for i in range(1,6):
        source = f'Section{clock}Source{i}'
        row = dict(source=source)
        try:
            offset, = [r['geometry'] for r in offsets if r['source']==source]
            refs = [part.CreateReferenceFromObject(sketch.GeometricElements.Item(name))
                    for name in (source+'_Projection',offset)]
            m = spa.GetMeasurable(refs[0])
            distance = m.GetMinimumDistance(refs[1])
            points = win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*9)
            m._oleobj_.Invoke(m._oleobj_.GetIDsOfNames('GetMinimumDistancePoints'),0,1,0,refs[1]._oleobj_,points)
            coords = list(points.value)
            row.update(local_profile_side(distance, coords[:3], coords[3:6], frame, profile['vertices_mm'], center_only=center_only))
            row.update(status='measured', offset=offset)
        except Exception as error:
            row.update(status='not_executed', reason=str(error))
        records.append(row)
    return dict(status='measured' if all(r['status']=='measured' for r in records) else 'not_executed',
                scope='one closest pair per projection, relative to ' + ('center' if center_only else 'profile vertices only'), curves=records)
