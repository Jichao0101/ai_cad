"""从新建Rib关联提取四处桥接端面及闭合边界，不沿用参考件BRep编号。"""
import math

from . import reference_rim, section_profile, section_pair_profiles
from .rim_guides import _values

CONTAINER = 'B45_RimEndSections'
ENDS = (('12', 'twelve', 'end'), ('9', 'nine', 'start'),
        ('9', 'nine', 'end'), ('6', 'six', 'start'))


def _face_name(selected):
    """将本次搜索的有界面转换为可编辑引用，保留实际Face描述。"""
    prefix = 'Selection_RSur:('
    if not selected.startswith(prefix+'Face:('):
        raise ValueError('Unsupported selected planar face reference')
    start = len(prefix)
    depth = 0
    for end in range(start+len('Face:'), len(selected)):
        depth += (selected[end] == '(') - (selected[end] == ')')
        if depth == 0:
            return ('RSur:('+selected[start:end+1]
                    +';WithPermanentBody;WithoutBuildError;WithSelectingFeatureSupport;MFBRepVersion_CXR15)')
    raise ValueError('Unbalanced selected planar face reference')


def _end_face(document, rib, guide, area, end):
    """按实际截面面积及引导端点所在平面唯一选端盖；不按搜索顺序猜测。"""
    part = document.Part
    spa = document.GetWorkbench('SPAWorkbench')
    samples = _values(spa.GetMeasurable(part.CreateReferenceFromObject(guide)), 'GetPointsOnCurve', 9)
    endpoint = samples[:3] if end == 'start' else samples[6:]
    selection = document.Selection
    selection.Clear()
    selection.Add(rib)
    try:
        selection.Search('Topology.CGMFace,sel')
        references = [selection.Item2(i).Reference for i in range(1, selection.Count2+1)]
    finally:
        selection.Clear()
    candidates = []
    for reference in references:
        measured = spa.GetMeasurable(reference)
        if measured.GeometryName != 7 or abs(measured.Area*1e6-area) > 1e-5:
            continue
        plane = _values(measured, 'GetPlane', 9)
        x, y = plane[3:6], plane[6:9]
        normal = [x[1]*y[2]-x[2]*y[1], x[2]*y[0]-x[0]*y[2], x[0]*y[1]-x[1]*y[0]]
        distance = abs(sum((a-b)*n for a,b,n in zip(endpoint,plane[:3],normal)))
        # 样件定位草图/引导端面偏差约9e-5mm；这是身份匹配容差，不是DS间隙。
        if distance <= .001:
            candidates.append(reference)
    if len(candidates) != 1:
        raise ValueError('Expected one unambiguous rim cap: '+rib.Name+'/'+end)
    return part.CreateReferenceFromBRepName(_face_name(candidates[0].DisplayName), rib)


def create(document):
    part = document.Part
    if any(part.HybridBodies.Item(i).Name == CONTAINER for i in range(1, part.HybridBodies.Count+1)):
        raise ValueError('Rim end sections already exist; do not replay')
    reference_rim.measure(document)
    body = part.Bodies.Item(reference_rim.BODY)
    guides = part.HybridBodies.Item('B30_RimGuides').HybridShapes
    references = []
    for clock, role, end in ENDS:
        profile = section_profile.measure(document) if clock == '9' else section_pair_profiles.measure(document, clock)
        if profile.get('profile_geometry_valid') != 1:
            raise ValueError('Invalid rim section '+clock+': '+
                             profile.get('profile_geometry_reason', 'geometry validity not established'))
        ref = _end_face(document, body.Shapes.Item('Rim'+clock), guides.Item(role+'_Trimmed'), profile['area_mm2'], end)
        references.append((clock, end, ref))
    support = part.HybridBodies.Add()
    support.Name = CONTAINER
    factory = part.HybridShapeFactory
    for clock, end, reference in references:
        name = 'Rim'+clock+'_'+end
        face = factory.AddNewExtract(reference)
        face.Name = name+'_Face'
        face.PropagationType = 3
        face.ComplementaryExtract = False
        face.IsFederated = False
        support.AppendHybridShape(face)
        part.UpdateObject(face)
        boundary = factory.AddNewBoundaryOfSurface(part.CreateReferenceFromObject(face))
        boundary.Name = name+'_Boundary'
        support.AppendHybridShape(boundary)
        part.UpdateObject(boundary)
    part.Update()
    return measure(document)


def verify_reopened(before, after):
    """按同一文件的端面绑定核对重开结果。等面积的两端仍须分别验证。"""
    names = {f'Rim{clock}_{end}' for clock, _, end in ENDS}
    for records in (before, after):
        if set(records) != names:
            raise ValueError('轮圈桥接端面不完整')
        seen = set()
        for name, row in records.items():
            ref = row.get('face_reference')
            if (not isinstance(ref, str) or not ref.strip() or ref in seen
                    or row.get('up_to_date') is not True or ref != before[name]['face_reference']):
                raise ValueError('轮圈端面引用重复、失效或变化：'+name)
            seen.add(ref)
            for key in ('area_mm2', 'perimeter_mm', 'closure_error_mm'):
                value = row.get(key)
                if (type(value) not in (int, float) or not math.isfinite(value)
                        or (not 0 <= value <= 1e-6 if key == 'closure_error_mm' else value <= 0)
                        or abs(value - before[name][key]) >= 1e-6):
                    raise ValueError('轮圈端面测量无效或重开不一致：'+name+'/'+key)


def measure(document):
    part = document.Part
    shapes = part.HybridBodies.Item(CONTAINER).HybridShapes
    spa = document.GetWorkbench('SPAWorkbench')
    records = {}
    for clock, _, end in ENDS:
        name = 'Rim'+clock+'_'+end
        face = shapes.Item(name+'_Face')
        boundary = shapes.Item(name+'_Boundary')
        area = spa.GetMeasurable(part.CreateReferenceFromObject(face)).Area*1e6
        curve = spa.GetMeasurable(part.CreateReferenceFromObject(boundary))
        length = curve.Length
        points = _values(curve, 'GetPointsOnCurve', 9)
        closure = math.dist(points[:3], points[6:])
        if (not all(math.isfinite(v) and v > 0 for v in (area, length))
                or closure > 1e-6 or not part.IsUpToDate(face) or not part.IsUpToDate(boundary)):
            raise ValueError('Invalid or stale rim end section: '+name)
        records[name] = {'area_mm2': area, 'perimeter_mm': length, 'closure_error_mm': closure,
                         'face_reference': face.Elem.DisplayName, 'up_to_date': True}
    return records
