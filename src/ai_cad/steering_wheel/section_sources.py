"""12/6点截面的关联源曲线；使用调用方显式提供的当前选区。

消费本运行A面及对称面，生成截线并提取其实际边。文档与流程状态归调用方。
默认创建/重开已验证；截面平面移动可能使边拓扑引用失效，不能视为上游拓扑改参已通过。
"""
import math

from ai_cad.guide_chain import TOLERANCE, matching_edges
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


def create(document, parameters):
    """关联求交并唯一选边；拒绝重放，不复制来源Part的冻结样条。"""
    validate(parameters)
    candidates = intersect(document, parameters['surface_path'], parameters['plane_path'])
    part = document.Part
    support = part.HybridBodies.Item(CONTAINER)
    crossing = support.HybridShapes.Item('ASurfaceSymmetryIntersection')
    factory = part.HybridShapeFactory
    bindings = {name: selected_edge(name, selector, candidates) for name, selector in parameters['curves'].items()}
    if len(set(bindings.values())) != len(bindings):
        raise InputSelectionError('截交曲线','多个截交角色对应同一条边，请重新选择。')
    try:
        verify_directed_curves(parameters['curves'], {k: candidates[i] for k,i in bindings.items()})
    except ValueError as error:
        raise InputSelectionError('截交曲线',str(error)) from error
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
    verify_directed_curves(parameters['curves'], result['curves'])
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
