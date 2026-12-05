"""从真实step2基线重建step3辐板；仅处理本样件的已核实构造关系。"""

import re

from . import cad_frame


def create_profile(doc, specification):
    """保留基准轴系和A面依赖，建立中性面、偏置交线及约束轮廓。"""
    part = doc.Part
    selection = doc.Selection
    selection.Search('CATPrtSearch.AxisSystem,all')
    try:
        axes = [selection.Item2(i).Value for i in range(1, selection.Count2 + 1)
                if selection.Item2(i).Value.Name == '基准坐标系']
    finally:
        selection.Clear()
    if len(axes) != 1:
        raise ValueError('Expected one source 基准坐标系')
    support = part.HybridBodies.Item('工作界面').HybridBodies.Add()
    support.Name = '2.辐板结构创建'
    part.InWorkObject = support
    factory = part.HybridShapeFactory
    plane_ref = part.CreateReferenceFromBRepName(specification['plane_reference'], axes[0])
    plane = factory.AddNewPlaneOffset(plane_ref, specification['plane_offset_mm'], False)
    support.AppendHybridShape(plane)
    plane.Name = '辐板中性面'
    part.Update()
    surface = part.HybridBodies.Item('输入').HybridBodies.Item('A面集合').HybridShapes.Item('A面')
    intersection = factory.AddNewIntersection(part.CreateReferenceFromObject(surface),
                                              part.CreateReferenceFromObject(plane))
    support.AppendHybridShape(intersection)
    intersection.Name = '辐板中性面与A面相交线'
    part.Update()
    offset = factory.AddNewCurvePar(part.CreateReferenceFromObject(intersection),
                                   part.CreateReferenceFromObject(plane),
                                   specification['foam_offset_mm'], False, False)
    support.AppendHybridShape(offset)
    offset.Name = '发泡厚度偏置'
    part.Update()
    sketch = support.HybridSketches.Add(part.CreateReferenceFromObject(plane))
    sketch.Name = '辐板草绘面'
    cad_frame.set_verified(sketch, specification['frame'])
    drawing = sketch.OpenEdition()
    try:
        projected = drawing.CreateProjection(part.CreateReferenceFromObject(offset))
        projected.Construction = True
        vertices = [drawing.CreatePoint(*xy) for xy in specification['vertices_mm']]
        lines = []
        for i, xy in enumerate(specification['vertices_mm']):
            end = specification['vertices_mm'][(i + 1) % len(vertices)]
            line = drawing.CreateLine(*xy, *end)
            line.StartPoint = vertices[i]
            line.EndPoint = vertices[(i + 1) % len(vertices)]
            line.ReportName = i + 1
            lines.append(line)
        ref = part.CreateReferenceFromObject
        horizontal = sketch.GeometricElements.Item(1).HorizontalReference
        vertical = sketch.GeometricElements.Item(1).VerticalReference
        constraints = sketch.Constraints
        # 顺序为上横边、左上斜边、左竖边、左下斜边、下横边、对称轴闭合边。
        for index in [0, 4]:
            constraints.AddBiEltCst(8, ref(lines[index]), ref(horizontal))
        for index in [2, 5]:
            constraints.AddBiEltCst(8, ref(lines[index]), ref(vertical))
        constraints.AddBiEltCst(2, ref(vertices[0]), ref(vertical))
        for index in [1, 2, 3, 4]:
            constraints.AddBiEltCst(2, ref(vertices[index]), ref(projected))
        for name, first, second, value in [
                ('辐板上边距', lines[0], horizontal, specification['top_mm']),
                ('辐板下边距', lines[4], horizontal, specification['bottom_mm']),
                ('辐板宽度', lines[2], lines[5], specification['width_mm'])]:
            constraint = constraints.AddBiEltCst(1, ref(first), ref(second))
            constraint.Name = name
            constraint.Dimension.Value = value
    finally:
        sketch.CloseEdition()
    part.Update()
    return sketch


def create_solid(doc, sketch, specification):
    """按原半侧轮廓生成对称厚度、四边圆角和底边侧面拔模。"""
    part = doc.Part
    body = part.Bodies.Add()
    body.Name = '辐板'
    part.InWorkObject = body
    pad = part.ShapeFactory.AddNewPad(sketch, specification['thickness_mm'] / 2)
    pad.IsSymmetric = True
    pad.Name = '凸台.1'
    part.Update()
    selection = doc.Selection
    selection.Add(body)
    selection.Search('Topology.CGMEdge,sel')
    edges = [selection.Item2(i).Reference for i in range(1, selection.Count2 + 1)]
    selection.Clear()
    # ReportName与参考草图一致；只取相邻侧面1/2、2/3、3/4、4/5的竖边。
    corners = {}
    for edge in edges:
        reports = re.findall(r';0:\(Brp:\(Sketch\.\d+;(\d+)\)\)', edge.DisplayName)
        pair = tuple(sorted(int(value) for value in reports))
        if pair in [(1, 2), (2, 3), (3, 4), (4, 5)]:
            corners[pair] = edge
    if len(corners) != 4:
        raise ValueError(f'Expected four profile corner edges; found {list(corners)}')
    fillet = part.ShapeFactory.AddNewEdgeFilletWithConstantRadius(
        corners[(1, 2)], 1, specification['edge_radius_mm'])
    for pair in [(2, 3), (3, 4), (4, 5)]:
        fillet.AddObjectToFillet(corners[pair])
    fillet.Name = '辐板边缘倒圆角'
    part.Update()
    selection.Add(body)
    selection.Search('Topology.CGMFace,sel')
    faces = [selection.Item2(i).Reference for i in range(1, selection.Count2 + 1)]
    selection.Clear()
    bottom = [face for face in faces
              if re.search(r'Face:\(Brp:\(Pad\.\d+;0:\(Brp:\(Sketch\.\d+;5\)\)', face.DisplayName)]
    if len(bottom) != 1:
        raise ValueError(f'Expected one bottom profile side face; found {len(bottom)}')
    plane = part.HybridBodies.Item('工作界面').HybridBodies.Item(
        '2.辐板结构创建').HybridShapes.Item('辐板中性面')
    u, v = specification['frame'][3:6], specification['frame'][6:9]
    pulling = [-(u[1]*v[2]-u[2]*v[1]), -(u[2]*v[0]-u[0]*v[2]),
               -(u[0]*v[1]-u[1]*v[0])]
    neutral = part.CreateReferenceFromObject(plane)
    # 历史create_draft已验证：独立中性平面需在创建后通过domain设置。
    empty = part.CreateReferenceFromName('')
    draft = part.ShapeFactory.AddNewDraft(bottom[0], empty, 0, empty,
                                         *pulling, 0, specification['draft_angle_deg'], 0)
    draft.DraftDomains.Item(1).NeutralElement = neutral
    draft.PartingElement = neutral
    draft.Name = '辐板拔模'
    part.Update()
    # 双侧定义未暴露于Automation：共享中性/分型面，以反向拉拔处理剩余半侧。
    # 第一侧更新后，同一草图边分裂为两张面；按质心所在半空间选择第二侧。
    import pythoncom
    import win32com.client
    selection.Add(body)
    selection.Search('Topology.CGMFace,sel')
    faces = [selection.Item2(i).Reference for i in range(1, selection.Count2 + 1)]
    selection.Clear()
    candidates = []
    for face in faces:
        if not re.search(r'Face:\(Brp:\(Pad\.\d+;0:\(Brp:\(Sketch\.\d+;5\)\)', face.DisplayName):
            continue
        measurable = doc.GetWorkbench('SPAWorkbench').GetMeasurable(face)
        center = win32com.client.VARIANT(
            pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0] * 3)
        measurable._oleobj_.Invoke(measurable._oleobj_.GetIDsOfNames('GetCOG'), 0, 1, 0, center)
        side = sum((center.value[i] - specification['frame'][i]) * -pulling[i] for i in range(3))
        if side > 0:
            candidates.append(face)
    if len(candidates) != 1:
        raise ValueError(f'Expected one remaining second-side face; found {len(candidates)}')
    second = part.ShapeFactory.AddNewDraft(candidates[0], empty, 0, empty,
                                          *[-value for value in pulling], 0,
                                          specification['draft_second_angle_deg'], 0)
    second.DraftDomains.Item(1).NeutralElement = neutral
    second.PartingElement = neutral
    second.Name = '辐板拔模第二侧'
    part.Update()
    return body


def assemble_and_mirror(doc, body):
    """沿用step2真实镜像平面，按step3顺序组合半轮圈/辐板后统一镜像。"""
    part = doc.Part
    rim = part.Bodies.Item('轮圈')
    previous_mirror = rim.Shapes.Item('使用XOZ平面镜像轮圈实体')
    plane_name = previous_mirror.MirroringPlane.DisplayName
    selection = doc.Selection
    selection.Clear()
    selection.Search('CATPrtSearch.AxisSystem,all')
    axes = [selection.Item2(i).Value for i in range(1, selection.Count2 + 1)
            if selection.Item2(i).Value.Name == '基准坐标系']
    selection.Clear()
    if len(axes) != 1:
        raise ValueError('Expected one source 基准坐标系 for mirror plane')
    selection.Add(previous_mirror)
    selection.Delete()
    selection.Clear()
    part.Update()
    part.InWorkObject = part.MainBody
    assembly = part.ShapeFactory.AddNewAssemble(body)
    assembly.Name = 'Assemble.辐板'
    part.Update()
    part.InWorkObject = part.MainBody
    plane = part.CreateReferenceFromBRepName(plane_name, axes[0])
    mirror = part.ShapeFactory.AddNewMirror(plane)
    mirror.Name = '使用XOZ平面镜像轮圈实体'
    part.Update()
