"""按真实step4构造重建辐条；当前先实现独立的中间段草图及薄壁凸台。"""
from . import cad_frame


def create_middle_blank(doc, specification):
    """保留源轴系引用及五个草图约束，不将最终定位体复制为结果体。"""
    part = doc.Part
    selection = doc.Selection
    selection.Clear()
    selection.Search('CATPrtSearch.AxisSystem,all')
    axes = [selection.Item2(i).Value for i in range(1, selection.Count2 + 1)
            if selection.Item2(i).Value.Name == '基准坐标系']
    selection.Clear()
    if len(axes) != 1:
        raise ValueError('Expected one source 基准坐标系')
    support = part.HybridBodies.Item('工作界面').HybridBodies.Add()
    support.Name = '4.辐条结构创建'
    plane = part.CreateReferenceFromBRepName(specification['plane_reference'], axes[0])
    sketch = support.HybridSketches.Add(plane)
    sketch.Name = '中间段草绘图'
    cad_frame.set_verified(sketch, specification['frame'])
    drawing = sketch.OpenEdition()
    try:
        line = drawing.CreateLine(*specification['start_mm'], *specification['end_mm'])
        line.ReportName = 1
        horizontal = sketch.GeometricElements.Item(1).HorizontalReference
        vertical = sketch.GeometricElements.Item(1).VerticalReference
        ref = part.CreateReferenceFromObject
        constraints = sketch.Constraints
        for point, axis, name, value, mode in [
                (line.StartPoint, vertical, '方向盘9点位置半径的70%', specification['position_u_mm'], 0),
                (line.StartPoint, horizontal, '方向盘高度的60%', specification['position_v_mm'], 0),
                (line.EndPoint, vertical, '偏移.429', abs(specification['end_mm'][0]), 1)]:
            constraint = constraints.AddBiEltCst(1, ref(point), ref(axis))
            constraint.Name = name
            constraint.Mode = mode
            if mode == 0:
                constraint.Dimension.Value = value
        angle = constraints.AddBiEltCst(6, ref(line), ref(horizontal))
        angle.Name = '底罩A面与XOY平面夹角'
        angle.AngleSector = 0
        angle.Dimension.Value = specification['angle_deg']
        length = constraints.AddMonoEltCst(5, ref(line))
        length.Name = '长度.433'
        length.Dimension.Value = specification['length_mm']
    finally:
        sketch.CloseEdition()
    part.Update()
    body = part.Bodies.Add()
    body.Name = '辐条中间段'
    part.InWorkObject = body
    pad = part.ShapeFactory.AddNewPad(sketch, specification['pad_half_length_mm'])
    pad.Name = '凸台.2'
    pad.IsThin = True
    pad.IsSymmetric = True
    parameters = part.Parameters.SubList(pad, True)
    for suffix, value in [('厚薄 1', specification['wall_1_mm']),
                          ('厚薄 2', specification['wall_2_mm'])]:
        matches = [parameters.Item(i) for i in range(1, parameters.Count + 1)
                   if parameters.Item(i).Name.endswith('\\' + suffix)]
        if len(matches) != 1:
            raise ValueError('Expected one pad thickness parameter: ' + suffix)
        matches[0].Value = value
    part.Update()
    return body
