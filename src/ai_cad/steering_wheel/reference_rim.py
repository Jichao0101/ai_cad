"""知识树0102/0103/0106：消费本运行三截面和引导构造轮圈分段。

本模块不打开、保存文档，也不管理任务状态。桥接及裁剪属于后续工序。
"""
import math

from . import sections, section_profile, section_pair_profiles


BODY = 'B40_Rim'
SEGMENTS = (('12', 'twelve'), ('9', 'nine'), ('6', 'six'))


def create(document):
    """使用已验证闭合轮廓创建三段实心Rib，拒绝在已有结果上重复创建。"""
    part = document.Part
    if any(part.Bodies.Item(i).Name == BODY for i in range(1, part.Bodies.Count+1)):
        raise ValueError('Rim body already exists; inspect prior result before replay')
    # 在产生实体前检查全部输入，避免将自交或失效截面送入实体内核。
    profiles = {}
    guides = part.HybridBodies.Item('B30_RimGuides').HybridShapes
    for clock, role in SEGMENTS:
        if clock == '9':
            measured = section_profile.measure(document)
        else:
            measured = section_pair_profiles.measure(document, clock)
        if measured.get('profile_geometry_valid') != 1:
            raise ValueError('Invalid rim section '+clock+': '+
                             measured.get('profile_geometry_reason', 'geometry validity not established'))
        sketch_name = 'Section9Offset' if clock == '9' else 'Section'+clock+'Offsets'
        profile = part.HybridBodies.Item('B30_Section'+clock).HybridSketches.Item(sketch_name)
        guide = guides.Item(role+'_Trimmed')
        if not part.IsUpToDate(guide):
            raise ValueError('Rim guide is not up to date: '+role)
        profiles[clock] = (profile, guide)
    body = part.Bodies.Add()
    body.Name = BODY
    for clock, _ in SEGMENTS:
        profile, guide = profiles[clock]
        sections.sweep(document, body, profile, guide, 'Rim'+clock)
    return measure(document)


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
    measured = document.GetWorkbench('SPAWorkbench').GetMeasurable(part.CreateReferenceFromObject(body))
    volume, area = measured.Volume*1e9, measured.Area*1e6
    if not all(math.isfinite(v) and v > 0 for v in (volume, area)) or not part.IsUpToDate(body):
        raise ValueError('Invalid rim segment solid measurement')
    return {'segments': records, 'volume_mm3': volume, 'area_mm2': area, 'up_to_date': True}
