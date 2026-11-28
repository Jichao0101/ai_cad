"""从真实step2基线重建step3辐板；仅处理本样件的已核实构造关系。"""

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
        for first, second, value in [(lines[0], horizontal, specification['top_mm']),
                                     (lines[4], horizontal, specification['bottom_mm']),
                                     (lines[2], lines[5], specification['width_mm'])]:
            constraints.AddBiEltCst(1, ref(first), ref(second)).Dimension.Value = value
    finally:
        sketch.CloseEdition()
    part.Update()
    return sketch
