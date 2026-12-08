"""轮圈桥接：零偏移关联闭合点、端面计算切向和原件耦合设置。

仅操作调用者文档；不拥有保存、任务或业务检查状态。
"""
import json
import math
from importlib.resources import files

from . import reference_rim, rim_end_sections
from .rim_guides import _values


def _specification():
    return json.loads(files(__package__).joinpath('reference_rim_bridges.json').read_text(encoding='utf-8'))['bridges']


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
                         _closing_vertex(document, boundary, end['corner_hint_mm']), face.Elem, end['name']))
        inputs.append((spec['name'], ends))
    for name, ends in inputs:
        part.InWorkObject = body
        feature = part.ShapeFactory.AddNewLoft()
        feature.Name = name
        loft = feature.HybridShape
        loft.SectionCoupling = 3
        loft.Relimitation = 1
        loft.CanonicalDetection = 2
        for boundary, orientation, vertex, _, end_name in ends:
            # 原生工厂将搜索顶点解析为持久关联引用；零偏移不是冻结坐标点。
            point = part.HybridShapeFactory.AddNewPointCoordWithReference(0.0, 0.0, 0.0, vertex)
            point.Name = end_name+'_ClosingPoint'
            part.HybridBodies.Item(rim_end_sections.CONTAINER).AppendHybridShape(point)
            part.UpdateObject(point)
            loft.AddSectionToLoft(boundary, orientation, part.CreateReferenceFromObject(point))
        loft.SetStartFaceForClosing(ends[0][3])
        loft.SetEndFaceForClosing(ends[1][3])
        loft.CompStartSectionTangent = 1
        loft.CompEndSectionTangent = 1
        loft.BooleanOperation = 2
        part.Update()
    return measure(document)


def _loft(feature):
    """重开后Shapes返回AnyObject，按官方接口查询原生Loft，避免依赖瞬时包装类型。"""
    import pythoncom
    import pywintypes
    import win32com.client
    return win32com.client.Dispatch(feature._oleobj_.QueryInterface(
        pywintypes.IID('{8cd8dac4-103d-0000-0280-020e60000000}'), pythoncom.IID_IDispatch))


def measure(document):
    import pythoncom
    import win32com.client
    part = document.Part
    body = part.Bodies.Item(reference_rim.BODY)
    settings = {}
    for spec in _specification():
        feature = body.Shapes.Item(spec['name'])
        loft = _loft(feature)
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
    shapes = part.HybridBodies.Item(rim_end_sections.CONTAINER).HybridShapes
    spa = document.GetWorkbench('SPAWorkbench')
    points = {}
    for spec in _specification():
        loft = _loft(body.Shapes.Item(spec['name']))
        for rank, end in enumerate(spec['ends'], 1):
            point = shapes.Item(end['name']+'_ClosingPoint')
            offsets = [point.X.Value, point.Y.Value, point.Z.Value]
            actual = _values(spa.GetMeasurable(part.CreateReferenceFromObject(point)), 'GetPoint', 3)
            source = _values(spa.GetMeasurable(point.PtRef), 'GetPoint', 3)
            if offsets != [0.0, 0.0, 0.0] or math.dist(actual, source) > 1e-6 or not part.IsUpToDate(point):
                raise ValueError('Closing point is not associated at zero offset')
            curve = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_DISPATCH, None)
            orientation = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
            closing = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_DISPATCH, None)
            loft._oleobj_.Invoke(loft._oleobj_.GetIDsOfNames('GetSectionFromLoft'),
                                0, 1, 0, rank, curve, orientation, closing)
            if (not closing.value or orientation.value != end['orientation']
                    or win32com.client.Dispatch(curve.value).DisplayName != end['name']+'_Boundary'):
                raise ValueError('Loft section reference or orientation mismatch')
            closing_ref = win32com.client.Dispatch(closing.value)
            if math.dist(_values(spa.GetMeasurable(closing_ref), 'GetPoint', 3), actual) > 1e-6:
                raise ValueError('Loft does not consume the associated closing point')
            points[end['name']] = {'offset_mm': offsets, 'coordinates_mm': actual,
                                   'source_reference': point.PtRef.DisplayName,
                                   'loft_closing_reference': closing_ref.DisplayName}
    result['closing_points'] = points
    return result
