"""样件9点约束轮廓；坐标只初始化求解器，关联和尺寸由原生约束维持。"""
from . import section_offset
from .inputs import resolve_object


def create(document, surface_path, specification):
    """向已定位的9点偏置草图补充A面交线、闭合轮廓及25项样件约束。"""
    part = document.Part
    sketch = part.HybridBodies.Item(section_offset.CONTAINER).HybridSketches.Item(section_offset.SKETCH)
    if sketch.Constraints.Count:
        raise ValueError('Section sketch already has constraints; do not replay')
    surface = resolve_object(part, surface_path)
    drawing = sketch.OpenEdition()
    try:
        intersection = drawing.CreateIntersection(part.CreateReferenceFromObject(surface))
        intersection.Construction = True
        intersection.Name = 'Section9SourceIntersection'
        # 当前偏置先于交线建立，按已有曲线名取得其对象，保持其辅助几何身份。
        sketch.GeometricElements.Item('标记.1').Construction = True
        objects = {'标记.1': intersection,
                   '横向': sketch.GeometricElements.Item(1).HorizontalReference,
                   '纵向': sketch.GeometricElements.Item(1).VerticalReference}
        for name, coordinates in specification['points'].items():
            point = drawing.CreatePoint(*coordinates)
            point.Name = 'Section9_' + name
            objects[name] = point
        for spec in specification['lines']:
            a, b = specification['points'][spec['start']], specification['points'][spec['end']]
            line = drawing.CreateLine(*a, *b)
            line.StartPoint, line.EndPoint = objects[spec['start']], objects[spec['end']]
            line.Construction = spec['construction']
            line.Name = 'Section9_' + spec['name']
            objects[spec['name']] = line
        constraints = sketch.Constraints
        for spec in specification['constraints']:
            refs = [part.CreateReferenceFromObject(objects[name]) for name in spec['refs']]
            factory = {1: constraints.AddMonoEltCst, 2: constraints.AddBiEltCst,
                       3: constraints.AddTriEltCst}[len(refs)]
            constraint = factory(spec['type'], *refs)
            constraint.Name = spec['name']
            constraint.Mode = spec['mode']
            for key in ('Orientation', 'Side', 'AngleSector'):
                if key in spec:
                    setattr(constraint, key, spec[key])
            # 测量尺寸只能读，不能把原件测得的距离转成驱动常量。
            if spec['mode'] == 0 and 'dimension' in spec:
                constraint.Dimension.Value = spec['dimension']
    finally:
        sketch.CloseEdition()
    part.Update()
    statuses = {sketch.Constraints.Item(i).Name: sketch.Constraints.Item(i).Status
                for i in range(1, sketch.Constraints.Count+1)}
    if any(status != 0 for status in statuses.values()):
        raise ValueError('Section constraints not satisfied: ' + str(statuses))
    return {'constraint_count': len(statuses), 'constraint_statuses': statuses,
            'up_to_date': bool(part.IsUpToDate(sketch))}
