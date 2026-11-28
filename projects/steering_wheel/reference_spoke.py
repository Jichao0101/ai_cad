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


def create_middle_cut(doc, specification):
    """投影A面两条源边，按端点间距约束建立切除边界，保留原始面依赖。"""
    import math
    import pythoncom
    import win32com.client
    part = doc.Part
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    selection = doc.Selection
    selection.Clear()
    selection.Search('CATPrtSearch.AxisSystem,all')
    axis = next(selection.Item2(i).Value for i in range(1, selection.Count2 + 1)
                if selection.Item2(i).Value.Name == '基准坐标系')
    selection.Clear()
    surface = part.HybridBodies.Item('输入').HybridBodies.Item('A面集合').HybridShapes.Item('A面')
    selection.Add(surface)
    selection.Search('Topology.CGMEdge,sel')
    edges = [selection.Item2(i).Reference for i in range(1, selection.Count2 + 1)]
    selection.Clear()
    references = []
    for pair in specification['source_face_pairs']:
        matches = [edge for edge in edges
                   if all(f'GSMBiDim.1;{face})' in edge.DisplayName for face in pair)]
        if len(matches) != 1:
            raise ValueError(f'Expected one source A-face edge for {pair}, found {len(matches)}')
        references.append(matches[0])
    sketch = support.HybridSketches.Add(part.CreateReferenceFromBRepName(
        specification['plane_reference'], axis))
    sketch.Name = '中间段边界草绘图'
    cad_frame.set_verified(sketch, specification['frame'])
    drawing = sketch.OpenEdition()
    try:
        for reference in references:
            drawing.CreateProjection(reference).Construction = True
        projected_points = []
        for i in range(1, sketch.GeometricElements.Count + 1):
            obj = sketch.GeometricElements.Item(i)
            if obj._oleobj_.GetTypeInfo().GetDocumentation(-1)[0] != 'Point2D':
                continue
            coordinates = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0] * 2)
            obj._oleobj_.Invoke(obj._oleobj_.GetIDsOfNames('GetCoordinates'), 0, 1, 0, coordinates)
            projected_points.append((list(coordinates.value), obj))
        anchors = []
        for expected in specification['anchor_uv_mm']:
            if not projected_points:
                raise ValueError('Projected A-face edges did not expose endpoints')
            coordinates, point = min(projected_points, key=lambda item: math.dist(item[0], expected))
            if math.dist(coordinates, expected) > 0.001:
                raise ValueError('Projected endpoint differs from reference boundary')
            anchors.append(point)
        vertices = [drawing.CreatePoint(*line['start']) for line in specification['lines']]
        lines = []
        for i, record in enumerate(specification['lines']):
            line = drawing.CreateLine(*record['start'], *record['end'])
            line.StartPoint = vertices[i]
            line.EndPoint = vertices[(i + 1) % 4]
            line.ReportName = record['report']
            lines.append(line)
        horizontal = sketch.GeometricElements.Item(1).HorizontalReference
        vertical = sketch.GeometricElements.Item(1).VerticalReference
        constraints = sketch.Constraints
        ref = part.CreateReferenceFromObject
        for i, line in enumerate(lines):
            constraints.AddBiEltCst(8, ref(line), ref(horizontal if i % 2 == 0 else vertical))
        for index, value in [(1, specification['inner_u_mm']), (3, specification['outer_u_mm'])]:
            constraints.AddBiEltCst(1, ref(lines[index]), ref(vertical)).Dimension.Value = value
        for point, line in zip(anchors, [lines[0], lines[2]]):
            constraints.AddBiEltCst(1, ref(point), ref(line)).Dimension.Value = specification['edge_clearance_mm']
        for line in [lines[0], lines[2]]:
            constraints.AddBiEltCst(1, ref(line), ref(horizontal)).Mode = 1
    finally:
        sketch.CloseEdition()
    part.Update()
    body = part.Bodies.Item('辐条中间段')
    # 原件保留闭合轮廓内侧；普通Pocket保留相反侧，改用可编辑保留域求交。
    retained = part.Bodies.Add()
    retained.Name = '中间段保留域'
    part.InWorkObject = retained
    pad = part.ShapeFactory.AddNewPad(sketch, specification['pocket_depth_mm'])
    pad.Name = '中间段边界保留域'
    pad.DirectionOrientation = 0
    part.Update()
    part.InWorkObject = body
    intersection = part.ShapeFactory.AddNewIntersect(retained)
    intersection.Name = '中间段边界保留'
    part.Update()
    return body
