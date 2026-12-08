"""12/6点截面的关联源曲线；选择器绑定已核对样件，不是任意CAS识别器。

消费本运行A面及对称面，生成截线并提取其实际边。文档与流程状态归调用方。
默认创建/重开已验证；截面平面移动可能使边拓扑引用失效，不能视为上游拓扑改参已通过。
"""
import json
import math
from importlib.resources import files

from .inputs import resolve_object
from .rim_guides import _topology, _match_edge, _editable_edge_name, _values

CONTAINER = 'B30_SectionSources'


def validate(parameters):
    if set(parameters) != {'surface_path','plane_path'}:
        raise ValueError('Section sources require surface_path and plane_path')
    if any(not isinstance(parameters[key],list) or not parameters[key] for key in parameters):
        raise ValueError('Explicit section source paths required')


def create(document, surface_path, plane_path):
    """关联求交并唯一选边；拒绝重放，不复制来源Part的冻结样条。"""
    part = document.Part
    surface = resolve_object(part, surface_path)
    plane = resolve_object(part, plane_path)
    if any(part.HybridBodies.Item(i).Name == CONTAINER for i in range(1, part.HybridBodies.Count+1)):
        raise ValueError('Section sources already exist; inspect prior result before retrying')
    spa = document.GetWorkbench('SPAWorkbench')
    reference = part.CreateReferenceFromObject
    _values(spa.GetMeasurable(reference(plane)), 'GetPlane', 9)
    specification = json.loads(files(__package__).joinpath('section_sources.json').read_text(encoding='utf-8'))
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
    bindings = {name: _match_edge(selector, candidates) for name, selector in specification['curves'].items()}
    if len(set(bindings.values())) != len(bindings):
        raise ValueError('Different section sources resolved to the same edge')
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
    return measure(document)


def measure(document):
    """读取真实提取曲线及父引用；不把长度正值当作工程验收。"""
    part = document.Part
    shapes = part.HybridBodies.Item(CONTAINER).HybridShapes
    spa = document.GetWorkbench('SPAWorkbench')
    specification = json.loads(files(__package__).joinpath('section_sources.json').read_text(encoding='utf-8'))
    crossing = shapes.Item('ASurfaceSymmetryIntersection')
    result = {'curves': {}, 'up_to_date': int(part.IsUpToDate(crossing)),
              'intersection_parents': [crossing.Element1.DisplayName, crossing.Element2.DisplayName]}
    for name in specification['curves']:
        curve = shapes.Item(name)
        measured = spa.GetMeasurable(part.CreateReferenceFromObject(curve))
        length = float(measured.Length)
        if not math.isfinite(length) or length <= 0:
            raise ValueError('Invalid section source length: '+name)
        result['curves'][name] = {'length_mm': length, 'samples_mm': _values(measured, 'GetPointsOnCurve', 9),
                                  'parent': curve.Elem.DisplayName}
        result['up_to_date'] &= int(part.IsUpToDate(curve))
    if not result['up_to_date']:
        raise ValueError('Section sources are not up to date')
    return result
