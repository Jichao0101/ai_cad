"""12/6点截面的关联源曲线；使用调用方显式提供的当前选区。

消费本运行A面及对称面，生成截线并提取其实际边。文档与流程状态归调用方。
默认创建/重开已验证；截面平面移动可能使边拓扑引用失效，不能视为上游拓扑改参已通过。
"""
import math

from ai_cad.guide_chain import TOLERANCE, matching_edges, ends
from .inputs import resolve_object, selected_edge, InputSelectionError
from .rim_guides import _topology, _editable_edge_name, _values

CONTAINER = 'B30_SectionSources'
CURVE_NAMES = tuple(f'Section{clock}Source{i}' for clock in ('12', '6') for i in range(1, 6))


def validate(parameters):
    if set(parameters) != {'surface_path','plane_path','curves'}:
        raise ValueError('Section sources require surface_path, plane_path and explicit curves')
    if any(not isinstance(parameters[key],list) or not parameters[key] for key in ('surface_path','plane_path')):
        raise ValueError('Explicit section source paths required')
    validate_curves(parameters['curves'])


def validate_curves(curves):
    """任务冻结与CAD执行共用曲线角色契约，不在校验时读取CAD。"""
    if not isinstance(curves, dict) or set(curves) != set(CURVE_NAMES):
        raise ValueError('Section source roles must cover five curves at each clock')
    seen = []
    for edge in curves.values():
        if (not isinstance(edge, dict) or set(edge) != {'length_mm','samples_mm'}
                or not isinstance(edge['samples_mm'], list) or len(edge['samples_mm']) != 9
                or any(type(v) not in (int,float) or not math.isfinite(v) for v in [edge['length_mm'],*edge['samples_mm']])
                or edge['length_mm'] <= 0):
            raise ValueError('Invalid section curve selector')
        if matching_edges(edge, seen):
            raise ValueError('Different section roles cannot select the same curve')
        seen.append(edge)


def intersect(document, surface_path, plane_path):
    """预览和正式构造共用真实面面求交；引用只在当前CAD线程内使用。"""
    part = document.Part
    surface = resolve_object(part, surface_path)
    plane = resolve_object(part, plane_path)
    if any(part.HybridBodies.Item(i).Name == CONTAINER for i in range(1, part.HybridBodies.Count+1)):
        raise ValueError('Section sources already exist; inspect prior result before retrying')
    spa = document.GetWorkbench('SPAWorkbench')
    reference = part.CreateReferenceFromObject
    _values(spa.GetMeasurable(reference(plane)), 'GetPlane', 9)
    support = part.HybridBodies.Add()
    support.Name = CONTAINER
    factory = part.HybridShapeFactory
    crossing = factory.AddNewIntersection(reference(surface), reference(plane))
    crossing.Name = 'ASurfaceSymmetryIntersection'
    support.AppendHybridShape(crossing)
    part.UpdateObject(crossing)
    candidates = []
    for ref in _topology(document, crossing, 'CGMEdge'):
        measured = spa.GetMeasurable(ref)
        candidates.append({'reference': ref, 'length_mm': float(measured.Length),
                           'samples_mm': _values(measured, 'GetPointsOnCurve', 9)})
    if not candidates or any(not math.isfinite(e['length_mm']) or e['length_mm'] <= 0 for e in candidates):
        raise ValueError('Intersection has no valid curve candidates')
    return candidates


def verify_directed_curves(expected, actual):
    """带符号偏置依赖曲线走向，必须逐角色核对首、中、末三个采样点。"""
    for name, selector in expected.items():
        curve = actual[name]
        samples = curve['samples_mm']
        length = curve['length_mm']
        if (not math.isfinite(length) or abs(length-selector['length_mm']) > TOLERANCE
                or len(samples) != 9 or not all(math.isfinite(v) for v in samples)
                or any(math.dist(samples[i:i+3], selector['samples_mm'][i:i+3]) > TOLERANCE
                       for i in (0, 3, 6))):
            raise ValueError(f'{name} 截交曲线位置或方向已改变，请重新核对截交角色')


def placement_binding(curves, observation, *, clocks=('12','6')):
    """按本件设计轴系识别两组曲线和 12 点测量端，拒绝跨区或选错极值。"""
    from .section_placement import frame_axes
    from .datum import dot
    origin,x,y,z = frame_axes(observation['frame9'])
    for name,edge in curves.items():
        samples = edge['samples_mm']
        sign = -1 if name.startswith('Section12') else 1
        for i in (0,3,6):
            relative = [a-b for a,b in zip(samples[i:i+3],origin)]
            if not (sign*dot(relative,x)>0 and abs(dot(relative,y))<=.001):
                raise InputSelectionError(name,name+' 不在本件对应的截面区域，请核对角色和基准。')
    anchors = {}
    for clock in clocks:
        numbers = {'12':(2,3),'6':(1,2)}[clock]
        u,v = observation['extremes_uv_mm'][clock]
        expected = [a+u*b+v*c for a,b,c in zip(origin,x,z)]
        pair = []
        for n in numbers:
            name = f'Section{clock}Source{n}'
            tips = ends(curves[name])
            matches = [i for i,point in enumerate(tips) if math.dist(point,expected)<=.001]
            if len(matches)!=1:
                raise InputSelectionError(name,f'{name} 未唯一连接本件 {clock} 点外侧极值，当前截面分段尚不支持。')
            pair.append(tips[matches[0]])
            anchors[name] = matches[0]
        if math.dist(*pair)>TOLERANCE:
            raise InputSelectionError(clock,clock+' 点截线在极值处不相接。')
    return anchors


def bind_candidates(selectors,candidates,observation=None):
    bindings = {name:selected_edge(name,selector,candidates) for name,selector in selectors.items()}
    if len(set(bindings.values())) != len(bindings):
        raise InputSelectionError('截交曲线','多个截交角色对应同一条边，自动识别未通过。')
    actual = {name:candidates[i] for name,i in bindings.items()}
    reversed_roles = []
    for name,edge in selectors.items():
        try:
            verify_directed_curves({name:edge},actual)
        except ValueError as error:
            # selected_edge 已核对三个采样点和长度。只在后续有独立定向的 12 点放行翻向。
            if observation is None or not name.startswith('Section12'):
                raise InputSelectionError(name,str(error)) from error
            reversed_roles.append(name)
    if observation is not None:
        placement_binding(actual,observation)
    return bindings, reversed_roles


def create(document, parameters, *, observation=None):
    """关联求交并唯一选边；拒绝重放，不复制来源Part的冻结样条。"""
    validate(parameters)
    candidates = intersect(document, parameters['surface_path'], parameters['plane_path'])
    part = document.Part
    support = part.HybridBodies.Item(CONTAINER)
    crossing = support.HybridShapes.Item('ASurfaceSymmetryIntersection')
    factory = part.HybridShapeFactory
    bindings, reversed_roles = bind_candidates(parameters['curves'],candidates,observation)
    for name, index in bindings.items():
        ref = part.CreateReferenceFromBRepName(_editable_edge_name(candidates[index]['reference'].DisplayName), crossing)
        curve = factory.AddNewExtract(ref)
        curve.PropagationType = 3
        curve.ComplementaryExtract = False
        curve.IsFederated = False
        curve.Name = name
        support.AppendHybridShape(curve)
        part.UpdateObject(curve)
    part.Update()
    result = measure(document)
    verify_directed_curves({k:candidates[i] for k,i in bindings.items()},result['curves'])
    if observation is not None:
        result['extreme_endpoints'] = placement_binding(result['curves'],observation)
        result['reversed_roles'] = reversed_roles
    return result


def measure_curves(document, curves):
    part = document.Part
    spa = document.GetWorkbench('SPAWorkbench')
    result = {}
    for name, curve in curves.items():
        if not part.IsUpToDate(curve):
            raise ValueError('Section source is not up to date: '+name)
        measured = spa.GetMeasurable(part.CreateReferenceFromObject(curve))
        length = float(measured.Length)
        if not math.isfinite(length) or length <= 0:
            raise ValueError('Invalid section source length: '+name)
        result[name] = {'length_mm': length, 'samples_mm': _values(measured, 'GetPointsOnCurve', 9),
                        'parent': curve.Elem.DisplayName}
    return result


def measure(document):
    """读取真实提取曲线及父引用；不把长度正值当作工程验收。"""
    part = document.Part
    shapes = part.HybridBodies.Item(CONTAINER).HybridShapes
    crossing = shapes.Item('ASurfaceSymmetryIntersection')
    if not part.IsUpToDate(crossing):
        raise ValueError('Section intersection is not up to date')
    return {'curves': measure_curves(document, {name:shapes.Item(name) for name in CURVE_NAMES}),
            'up_to_date': 1,
            'intersection_parents': [crossing.Element1.DisplayName, crossing.Element2.DisplayName]}


def source_snapshot(record):
    """偏置只消费本次截线工序登记的几何，父引用名称由各文档独立记录。"""
    data = record['measurements']
    if data.get('up_to_date') != 1:
        raise ValueError('本次截交曲线尚未更新')
    curves = {name:{k:edge[k] for k in ('length_mm','samples_mm')}
              for name,edge in data['curves'].items()}
    validate_curves(curves)
    return curves
