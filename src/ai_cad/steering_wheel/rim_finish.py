"""知识树0115及样件镜像：关联XOZ支撑裁剪负Y半轮圈，再镜像实体。"""
import math

from . import reference_rim, reference_rim_bridges, native_datum
from .rim_guides import _values
from .datum import dot, unit


def _plane(document):
    part = document.Part
    axis = part.AxisSystems.Item(native_datum.AXIS)
    origin = _values(axis, 'GetOrigin', 3)
    y = unit(_values(axis, 'GetYAxis', 3))
    reference = axis.YAxisDirection
    plane = _values(document.GetWorkbench('SPAWorkbench').GetMeasurable(reference), 'GetPlane', 9)
    x, z = plane[3:6], plane[6:9]
    normal = unit([x[1]*z[2]-x[2]*z[1], x[2]*z[0]-x[0]*z[2], x[0]*z[1]-x[1]*z[0]])
    alignment = dot(normal, y)
    if (abs(abs(alignment)-1) > 1e-8 or abs(dot([a-b for a,b in zip(origin,plane[:3])],normal)) > 1e-6
            or not part.IsUpToDate(axis)):
        raise ValueError('Associative Y support does not coincide with axis XOZ plane')
    # CatSplitSide: Positive=0、Negative=1；保留轴系负Y，不猜测支撑面法向。
    return reference, 1 if alignment > 0 else 0, origin, y


def _solid(document):
    part = document.Part
    body = part.Bodies.Item(reference_rim.BODY)
    measurable = document.GetWorkbench('SPAWorkbench').GetMeasurable(part.CreateReferenceFromObject(body))
    volume, area = measurable.Volume*1e9, measurable.Area*1e6
    if not all(math.isfinite(v) and v > 0 for v in (volume, area)) or not part.IsUpToDate(body):
        raise ValueError('Invalid finished rim solid')
    return {'volume_mm3': volume, 'area_mm2': area, 'cog_mm': _values(measurable, 'GetCOG', 3)}


def create(document):
    part = document.Part
    body = part.Bodies.Item(reference_rim.BODY)
    names = {body.Shapes.Item(i).Name for i in range(1, body.Shapes.Count+1)}
    if names.intersection({'RimXOZSplit', 'RimXOZMirror'}):
        raise ValueError('Rim finish already exists; do not replay')
    reference_rim_bridges.measure(document)
    plane, side, origin, y = _plane(document)
    before = _solid(document)
    part.InWorkObject = body
    split = part.ShapeFactory.AddNewSplit(plane, side)
    split.Name = 'RimXOZSplit'
    part.Update()
    half = _solid(document)
    if half['volume_mm3'] >= before['volume_mm3'] or dot([a-b for a,b in zip(half['cog_mm'],origin)],y) >= 0:
        raise ValueError('Split did not retain the negative-Y half rim')
    part.InWorkObject = body
    mirror = part.ShapeFactory.AddNewMirror(plane)
    mirror.Name = 'RimXOZMirror'
    part.Update()
    result = measure(document)
    result['before_split'] = before
    result['retained_half'] = half
    return result


def measure(document):
    part = document.Part
    body = part.Bodies.Item(reference_rim.BODY)
    plane, side, origin, y = _plane(document)
    split, mirror = body.Shapes.Item('RimXOZSplit'), body.Shapes.Item('RimXOZMirror')
    if (split.SplittingSide != side or split.Surface.DisplayName != plane.DisplayName
            or mirror.MirroringPlane.DisplayName != plane.DisplayName
            or not part.IsUpToDate(split) or not part.IsUpToDate(mirror)):
        raise ValueError('Rim finish lost its declared plane, side or update state')
    result = _solid(document)
    signed_cog = dot([a-b for a,b in zip(result['cog_mm'],origin)],y)
    if abs(signed_cog) > 1e-5:
        raise ValueError('Finished rim center of gravity is off its symmetry plane')
    spa = document.GetWorkbench('SPAWorkbench')
    half_volume = spa.GetMeasurable(part.CreateReferenceFromObject(split)).Volume*1e9
    mirror_volume = spa.GetMeasurable(part.CreateReferenceFromObject(mirror)).Volume*1e9
    if abs(half_volume-mirror_volume) > 1e-5:
        raise ValueError('Original and mirrored half volumes differ')
    # CATIA Exact Measurement文档也声明体积相对容差，不能要求严格可加。
    # 本技术回归采用1ppm求和差，并独立校验两半体积及重心；不代表DS几何公差。
    if not math.isclose(result['volume_mm3'], half_volume+mirror_volume, rel_tol=1e-6, abs_tol=1e-5):
        raise ValueError('Finished volume differs from the sum of its two halves')
    result.update(plane_reference=plane.DisplayName, split_side=side, cog_y_mm=signed_cog, up_to_date=True)
    result.update(half_volume_mm3=half_volume, mirrored_half_volume_mm3=mirror_volume)
    result['volume_sum_error_mm3'] = result['volume_mm3']-half_volume-mirror_volume
    return result
