"""未登记的轮圈桥接草案；闭合点引用尚未通过真实CAD验收。

当前AddSectionToLoft拒绝搜索顶点引用，不得将本模块加入生产工作流。
保留端面切向、耦合和方向设置，供继续解决关联闭合点后验收。
"""
import json
import math
from pathlib import Path

from . import reference_rim, rim_end_sections
from .rim_guides import _values


def _specification():
    return json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))['bridges']


def _closing_vertex(document, boundary, hint):
    """样件坐标仅用于唯一识别已有顶点；不创建固定坐标点。"""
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
            candidates.append((math.dist(point, hint), reference))
    finally:
        selection.Clear()
    candidates.sort(key=lambda item: item[0])
    # 拒绝缺点或候选间没有明显距离分离的情况，不把任意新CAS默认为同一顶点。
    if len(candidates) != 10 or candidates[1][0] <= max(.001, 4*candidates[0][0]):
        raise ValueError('Ambiguous sample closing vertex: '+boundary.Name)
    # SelectedElement.Reference本身就是CATIAReference；不要重写邻接顶点BRep。
    return candidates[0][1]


def create(document):
    part = document.Part
    body = part.Bodies.Item(reference_rim.BODY)
    specs = _specification()
    names = {body.Shapes.Item(i).Name for i in range(1, body.Shapes.Count+1)}
    if any(spec['name'] in names for spec in specs):
        raise ValueError('Rim bridge already exists; inspect prior result before replay')
    rim_end_sections.measure(document)
    shapes = part.HybridBodies.Item(rim_end_sections.CONTAINER).HybridShapes
    inputs = []
    for spec in specs:
        ends = []
        for end in spec['ends']:
            boundary = shapes.Item(end['name']+'_Boundary')
            face = shapes.Item(end['name']+'_Face')
            ends.append((part.CreateReferenceFromObject(boundary), end['orientation'],
                         _closing_vertex(document, boundary, end['corner_hint_mm']), face.Elem))
        inputs.append((spec['name'], ends))
    for name, ends in inputs:
        part.InWorkObject = body
        feature = part.ShapeFactory.AddNewLoft()
        feature.Name = name
        loft = feature.HybridShape
        loft.SectionCoupling = 3
        loft.Relimitation = 1
        loft.CanonicalDetection = 2
        for boundary, orientation, point, _ in ends:
            loft.AddSectionToLoft(boundary, orientation, point)
        loft.SetStartFaceForClosing(ends[0][3])
        loft.SetEndFaceForClosing(ends[1][3])
        loft.CompStartSectionTangent = 1
        loft.CompEndSectionTangent = 1
        loft.BooleanOperation = 2
        part.Update()
    return measure(document)


def measure(document):
    part = document.Part
    body = part.Bodies.Item(reference_rim.BODY)
    settings = {}
    for spec in _specification():
        feature = body.Shapes.Item(spec['name'])
        loft = feature.HybridShape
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
    return result
