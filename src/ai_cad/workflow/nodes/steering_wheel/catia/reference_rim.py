"""知识树0102/0103/0106：消费本运行三截面和引导构造轮圈分段。

本模块不打开、保存文档，也不管理任务状态。桥接及裁剪属于后续工序。
"""
from ai_cad.operators.cad.construction import ops
import math

from . import cad_frame, rim_guides, sections, section_profile, section_pair_profiles
from .inputs import resolve_object


BODY = 'B40_Rim'
SEGMENTS = (('12', 'twelve'), ('9', 'nine'), ('6', 'six'))


def verify_inputs(clock, expected, current, frame, guide_length, guide_samples):
    """用上游有序顶点、定位轴系和有向引导端点识别同名但解支不同的截面。"""
    role = dict(SEGMENTS)[clock]
    initial = expected['source' if clock == '6' else 'profile'+clock]['measurements']
    axis = expected['frame'+clock]['measurements']['axis_data' if clock == '9' else 'frame']
    guide = expected['guides']['measurements']['guides'][role]
    if (len(axis) != 9 or len(frame) != 9 or
            not all(math.isclose(a,b,abs_tol=1e-7,rel_tol=0) and math.isfinite(a)
                    for a,b in zip(axis,frame))):
        raise ValueError(clock+' 点轮圈截面定位轴系与偏置工序不一致')
    old, new = initial['vertices_mm'], current['vertices_mm']
    if len(old) != 10 or len(new) != 10 or any(len(point) != 2 for point in old+new):
        raise ValueError(clock+' 点截面缺少完整的十个平面顶点')
    deltas = [math.dist(a,b) for a,b in zip(old,new)]
    if (initial.get('profile_geometry_valid') != 1 or not all(d <= 1e-5 for d in deltas)
            or not math.isclose(initial['width_mm'],current['width_mm'],rel_tol=0,abs_tol=1e-7)):
        raise ValueError(clock+' 点轮圈截面顶点或宽度与本次轮廓工序不一致')
    samples = guide['samples_mm']
    if (not math.isfinite(guide_length) or guide_length <= 0 or
            not math.isclose(guide_length,guide['trimmed_length_mm'],rel_tol=0,abs_tol=.001)
            or len(guide_samples)!=9 or len(samples)!=9
            or rim_guides._orientation(guide_samples,[samples[:3],samples[6:]]) != 1):
        raise ValueError(clock+' 点轮圈引导线长度或方向与本次裁剪结果不一致')
    return {'width_mm':current['width_mm'], 'max_vertex_delta_mm':max(deltas),
            'guide_length_mm':guide_length, 'guide_endpoints_mm':[guide_samples[:3], guide_samples[6:]]}


def create(document, inputs):
    """使用已验证闭合轮廓创建三段实心Rib，拒绝在已有结果上重复创建。"""
    part = document.Part
    if any(part.Bodies.Item(i).Name == BODY for i in range(1, part.Bodies.Count+1)):
        raise ValueError('Rim body already exists; inspect prior result before replay')
    # 在产生实体前检查全部输入，避免将自交或失效截面送入实体内核。
    profiles = {}
    measurements = {}
    for clock, role in SEGMENTS:
        if clock == '9':
            measured = section_profile.measure(document)
        else:
            measured = section_pair_profiles.measure(document, clock)
        if measured.get('profile_geometry_valid') != 1:
            raise ValueError('Invalid rim section '+clock+': '+
                             measured.get('profile_geometry_reason', 'geometry validity not established'))
        sketch_name = 'Section9Offset' if clock == '9' else 'Section'+clock+'Offsets'
        profile = resolve_object(part, [{'collection':'HybridBodies','name':'B30_Section'+clock},
                                        {'collection':'HybridSketches','name':sketch_name}])
        guide = resolve_object(part, [{'collection':'HybridBodies','name':'B30_RimGuides'},
                                      {'collection':'HybridShapes','name':role+'_Trimmed'}])
        if not part.IsUpToDate(guide):
            raise ValueError('Rim guide is not up to date: '+role)
        profiles[clock] = (profile, guide)
        measurements[clock] = measured
    verified = {}
    spa = ops().metrology(document)
    for clock, (profile, guide) in profiles.items():
        curve = spa.GetMeasurable(ops().references(part)(guide))
        verified[clock] = verify_inputs(clock, inputs, measurements[clock], cad_frame.read(profile),
                                        float(curve.Length), rim_guides._values(curve, 'GetPointsOnCurve', 9))
    body = part.Bodies.Add()
    body.Name = BODY
    for clock, _ in SEGMENTS:
        profile, guide = profiles[clock]
        try:
            sections.sweep(document, body, profile, guide, 'Rim'+clock)
        except Exception as exc:
            role = dict(SEGMENTS)[clock]
            interval = inputs['guides']['measurements']['guides'][role].get('retained_interval')
            failure = NineSweepUpdateError if clock=='9' and isinstance(exc, sections.RibUpdateError) else RuntimeError
            raise failure(f'{clock} 点轮圈扫掠失败，检查本段截面、引导连续性及第 05 步保留区间 {interval}。{exc}') from exc
    return {**measure(document), 'input_readback':verified,
            'input_sha256':{key:record['sha256'] for key,record in inputs.items()}}


class NineSweepUpdateError(RuntimeError):
    """9 点引导和截面已核对，扫掠特征更新失败。"""


def measure(document):
    """读回实际实体和输入引用；只判技术构造，不冒充工程或连续性检查。"""
    part = document.Part
    body = part.Bodies.Item(BODY)
    records = {}
    for clock, role in SEGMENTS:
        rib = body.Shapes.Item('Rim'+clock)
        sketch_name = 'Section9Offset' if clock == '9' else 'Section'+clock+'Offsets'
        if (rib.Sketch.Name != sketch_name or rib.CenterCurveElement.DisplayName != role+'_Trimmed'
                or rib.IsThin or rib.MoveProfileToPath or not part.IsUpToDate(rib)):
            raise ValueError('Unexpected rim segment input or state: '+clock)
        records[clock] = {'profile': rib.Sketch.Name, 'guide': rib.CenterCurveElement.DisplayName,
                          'up_to_date': True}
    measured = ops().metrology(document).GetMeasurable(ops().references(part)(body))
    volume, area = measured.Volume*1e9, measured.Area*1e6
    if not all(math.isfinite(v) and v > 0 for v in (volume, area)) or not part.IsUpToDate(body):
        raise ValueError('Invalid rim segment solid measurement')
    return {'segments': records, 'volume_mm3': volume, 'area_mm2': area, 'up_to_date': True}
