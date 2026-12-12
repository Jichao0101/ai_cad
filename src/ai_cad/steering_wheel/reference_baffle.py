"""消费本运行轴系、A面及轮圈构造辐板，不接收原阶段件的固定引用。"""

import math
import re

from . import cad_frame
from .inputs import resolve_object
from .native_datum import _values
from .datum import dot, unit
from .section_profile import _coordinates, _polygon_measurement


def planar_inclination_deg(face_normal, axis):
    """有向法向与参考轴的夹角余角。符号随法向翻转，不能直接判断倒扣。"""
    cosine = dot(unit(face_normal), unit(axis))
    return math.degrees(math.asin(max(-1.0, min(1.0, cosine))))


def _upstream_axis(part, bindings):
    axis = resolve_object(part, bindings['axis_path'])
    if not part.IsUpToDate(axis) or axis.OriginType != 0 or axis.ZAxisType != 0:
        raise ValueError('Baffle requires an updated geometric origin and positive column direction')
    return axis, _values(axis, 'GetOrigin', 3), unit(_values(axis, 'GetZAxis', 3))


def measure_planes(doc, body, specification):
    """同一次面遍历分别提供平面侧壁倾角观察和端面间距检查。"""
    part = doc.Part
    spa = doc.GetWorkbench('SPAWorkbench')
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('2.辐板结构创建')
    def plane_frame(feature):
        values = _values(spa.GetMeasurable(part.CreateReferenceFromObject(feature)), 'GetPlane', 9)
        a, b = values[3:6], values[6:9]
        normal = unit([a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]])
        return values[:3], normal
    origin, normal = plane_frame(support.HybridShapes.Item('辐板中性面'))
    base, base_normal = plane_frame(support.HybridShapes.Item('辐板关联XY基面'))
    if abs(abs(dot(normal, base_normal))-1) > 1e-8:
        raise ValueError('Baffle neutral and base planes are not parallel')
    _, axis_origin, z = _upstream_axis(part, specification['upstream_bindings'])

    def axial_position(point, n):
        # 平面与管柱轴的交点坐标，翻转平面自身法向不改变符号。
        projection = dot(n, z)
        if abs(abs(projection)-1) > 1e-8:
            raise ValueError('Baffle plane is not perpendicular to the upstream Z axis')
        return dot([p-o for p, o in zip(point, axis_origin)], n) / projection

    base_z = axial_position(base, base_normal)
    neutral_z = axial_position(origin, normal)
    selection = doc.Selection
    selection.Clear(); selection.Add(body)
    try:
        selection.Search('Topology.CGMFace,sel')
        faces = [selection.Item2(i).Reference for i in range(1, selection.Count2+1)]
    finally:
        selection.Clear()
    offsets = []
    sides = []
    nonplanar = 0
    for index, face in enumerate(faces, 1):
        measurable = spa.GetMeasurable(face)
        if measurable.GeometryName != 7:
            nonplanar += 1
            continue
        values = _values(measurable, 'GetPlane', 9)
        a, b = values[3:6], values[6:9]
        axis = unit([a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]])
        if abs(abs(dot(normal, axis))-1) <= 1e-8:
            offsets.append(axial_position(values[:3], axis) - neutral_z)
        else:
            angle = planar_inclination_deg(axis, normal)
            sides.append({'face_index': index, 'plane_normal': axis,
                          'frame_angle_deg': angle, 'absolute_angle_deg': abs(angle)})
    if not offsets or not all(math.isfinite(v) for v in offsets):
        raise ValueError('Baffle has no measurable parallel planar caps')
    levels = []
    for offset in sorted(offsets):
        if not levels or abs(offset-levels[-1]) > 1e-6: levels.append(offset)
    if len(levels) != 2 or not levels[0] < 0 < levels[1]:
        raise ValueError('Baffle requires exactly two distinct cap planes straddling the neutral plane')
    separation = levels[1]-levels[0]
    neutral_distance = neutral_z - base_z
    reserve = neutral_distance + levels[0]
    if not math.isfinite(neutral_distance): raise ValueError('Invalid neutral plane distance')
    expected, expected_reserve = validate_thickness(specification)
    expected_neutral = expected_reserve + expected/2
    errors = {'thickness_error_mm': separation-expected,
              'base_axis_offset_mm': base_z,
              'bottom_reserve_error_mm': reserve-expected_reserve,
              'neutral_offset_error_mm': neutral_distance-expected_neutral,
              'half_symmetry_error_mm': abs(levels[0]+levels[1])}
    thickness = {'status': 'measured', 'method': 'parallel_planar_caps_and_geometric_support_planes',
            'scope': 'baffle solid before assembly; cap separation, not regional minimum wall thickness',
            'reference_direction': 'upstream_axis_positive_z',
            'bottom_reserve_mm': reserve, 'expected_bottom_reserve_mm': expected_reserve,
            'cap_separation_mm': separation, 'neutral_to_base_mm': neutral_distance,
            'cap_offsets_from_neutral_mm': levels, 'parallel_cap_face_count': len(offsets),
            'expected_thickness_mm': expected, 'expected_neutral_offset_mm': expected_neutral,
            **errors, 'technical_tolerance_mm': 1e-6,
            'technical_consistency': all(abs(value) <= 1e-6 for value in errors.values())}

    angles = [row['absolute_angle_deg'] for row in sides]
    inclination = {
        'status': 'measured' if sides else 'not_executed',
        'method': 'planar_sides_relative_to_neutral_plane_normal',
        'scope': 'pre-assembly baffle; frame sign only, not outward normal or release direction',
        'reference_axis': normal, 'face_count': len(faces), 'cap_count': len(offsets),
        'nonplanar_count': nonplanar, 'planar_sides': sides,
        'min_absolute_deg': min(angles, default=None), 'max_absolute_deg': max(angles, default=None)}
    if not sides:
        inclination['reason'] = '没有可测的非端面平面侧壁'
    return {'q06_measurement': thickness, 'q03_planar_observation': inclination}


def validate_thickness(specification):
    if 'plane_offset_mm' in specification:
        raise ValueError('Neutral offset is derived; plane_offset_mm is unsupported')
    thickness = specification['thickness_mm']
    reserve = specification['bottom_reserved_thickness_mm']
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
           for v in (thickness, reserve)) or thickness <= 0 or reserve < 0:
        raise ValueError('Baffle thickness must be positive and bottom reserve nonnegative finite mm')
    return thickness, reserve


def create_profile(doc, specification):
    """保留基准轴系和A面依赖，建立中性面、偏置交线及约束轮廓。"""
    thickness, reserve = validate_thickness(specification)
    part = doc.Part
    neutral_offset = reserve + thickness / 2
    bindings = specification['upstream_bindings']
    factory = part.HybridShapeFactory
    if set(bindings) != {'axis_path', 'surface_path'}:
        raise ValueError('Baffle bindings require axis_path and surface_path')
    if 'plane_reference' in specification or 'frame' in specification:
        raise ValueError('Bound baffle must derive its plane and frame from upstream')
    axis, origin, z = _upstream_axis(part, bindings)
    surface = resolve_object(part, bindings['surface_path'])
    x, y = [unit(_values(axis, method, 3)) for method in ('GetXAxis', 'GetYAxis')]
    # 新链保留旧辐板工序的容器命名，供已有实体/辐条步骤消费；不复制阶段成品。
    roots = [part.HybridBodies.Item(i) for i in range(1, part.HybridBodies.Count+1)
             if part.HybridBodies.Item(i).Name == '工作界面']
    if len(roots) > 1:
        raise ValueError('Ambiguous baffle support root')
    root = roots[0] if roots else part.HybridBodies.Add()
    root.Name = '工作界面'
    if any(root.HybridBodies.Item(i).Name == '2.辐板结构创建' for i in range(1,root.HybridBodies.Count+1)):
        raise ValueError('Baffle profile already exists; do not replay')
    support = root.HybridBodies.Add()
    base = factory.AddNewPlaneNormal(axis.ZAxisDirection, axis.OriginPoint)
    base.Name = '辐板关联XY基面'
    support.AppendHybridShape(base)
    part.UpdateObject(base)
    plane_ref = part.CreateReferenceFromObject(base)
    values = _values(doc.GetWorkbench('SPAWorkbench').GetMeasurable(plane_ref), 'GetPlane', 9)
    a, b = values[3:6], values[6:9]
    normal = unit([a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]])
    if abs(abs(dot(normal, z))-1) > 1e-8 or abs(dot([v-o for v,o in zip(values[:3],origin)],z)) > 1e-6:
        raise ValueError('Baffle base plane does not match upstream axis XY')
    reverse = dot(normal, z) < 0
    frame = [o + neutral_offset*v for o,v in zip(origin,z)] + y + [-v for v in x]
    support.Name = '2.辐板结构创建'
    part.InWorkObject = support
    plane = factory.AddNewPlaneOffset(plane_ref, neutral_offset, reverse)
    support.AppendHybridShape(plane)
    plane.Name = '辐板中性面'
    thickness_parameter = part.Parameters.CreateDimension('AiCad_BaffleThickness', 'LENGTH', 0.)
    thickness_parameter.ValuateFromString(format(thickness, '.17g') + 'mm')
    reserve_parameter = part.Parameters.CreateDimension('AiCad_BaffleBottomReserve', 'LENGTH', 0.)
    reserve_parameter.ValuateFromString(format(reserve, '.17g') + 'mm')
    name = part.Parameters.GetNameToUseInRelation
    part.Relations.CreateFormula('AiCad_BaffleNeutralOffset', '', plane.Offset,
                                 name(reserve_parameter) + ' + ' + name(thickness_parameter) + ' / 2')
    part.Update()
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
    cad_frame.set_verified(sketch, frame)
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


def measure_profile(doc, sketch, specification):
    """读取实际六边轮廓；核对请求尺寸与构造有效性，不增加业务放差。"""
    if not doc.Part.IsUpToDate(sketch):
        raise ValueError('Baffle profile is not up to date')
    if sketch.Constraints.Count != 12:
        raise ValueError('Expected twelve baffle profile constraints')
    lines = {}
    for index in range(1, sketch.GeometricElements.Count+1):
        element = sketch.GeometricElements.Item(index)
        if element._oleobj_.GetTypeInfo().GetDocumentation(-1)[0] != 'Line2D' or element.Construction:
            continue
        identity = element.ReportName
        if identity in lines or identity not in range(1,7):
            raise ValueError('Ambiguous baffle profile line identity')
        lines[identity] = element
    if set(lines) != set(range(1,7)):
        raise ValueError('Baffle profile requires six construction-owned edges')
    vertices = [_coordinates(lines[i].StartPoint) for i in range(1,7)]
    ends = [_coordinates(lines[i].EndPoint) for i in range(1,7)]
    expected = [specification[name] for name in ('top_mm','bottom_mm','width_mm')]
    if not all(math.isfinite(v) for point in vertices+ends for v in point) or not all(math.isfinite(v) for v in expected):
        raise ValueError('Nonfinite baffle profile measurement')
    closure = max(math.dist(ends[i],vertices[(i+1)%6]) for i in range(6))
    top = (vertices[0][1]+vertices[1][1])/2
    bottom = -(vertices[4][1]+vertices[5][1])/2
    # 此半侧轮廓位于草图负X侧，保留符号以识别求解器切换到镜像分支。
    width = vertices[5][0]-vertices[2][0]
    alignment = max(abs(vertices[0][1]-vertices[1][1]), abs(vertices[4][1]-vertices[5][1]),
                    abs(vertices[2][0]-vertices[3][0]), abs(vertices[0][0]),abs(vertices[5][0]))
    return {'unsatisfied_constraints':sum(sketch.Constraints.Item(i).Status!=0 for i in range(1,13)),
            'up_to_date':1, 'closed_max_error_mm':closure, 'profile_alignment_error_mm':alignment,
            'top_mm':top, 'bottom_mm':bottom, 'width_mm':width,
            'profile_dimension_error_mm':max(abs(actual-target) for actual,target in zip((top,bottom,width),expected)),
            'vertices_mm':vertices, **_polygon_measurement(vertices)}


def verify_profile_input(before, current):
    """同一运行的求解结果必须保持六条边的顺序与解支，不能只比较草图外廓宽高。"""
    for row in (before, current):
        if (row.get('profile_geometry_valid') != 1 or row.get('up_to_date') != 1
                or row.get('unsatisfied_constraints') != 0
                or not 0 <= row['closed_max_error_mm'] <= 1e-7
                or not 0 <= row['profile_alignment_error_mm'] <= 1e-6
                or not 0 <= row['profile_dimension_error_mm'] <= 1e-6):
            raise ValueError('辐板草图失效或尺寸与请求不符')
        if len(row['vertices_mm']) != 6 or any(len(p) != 2 for p in row['vertices_mm']):
            raise ValueError('辐板需六个有序平面顶点')
    errors = [math.dist(p,q) for p,q in zip(before['vertices_mm'], current['vertices_mm'])]
    if not all(error <= 1e-6 for error in errors):
        raise ValueError('辐板草图重开后的顶点与本次求解结果不符')
    return max(errors)


def fillet_corners(edges):
    """每一对相邻侧面只能共享一条候选边。重复或跨草图的引用不能用于倒圆角。"""
    corners = {}
    sketches = set()
    for edge in edges:
        reports = re.findall(r';0:\(Brp:\(Sketch\.(\d+);(\d+)\)\)', edge.DisplayName)
        pair = tuple(sorted(int(value) for _,value in reports))
        if pair not in ((1, 2), (2, 3), (3, 4), (4, 5)):
            continue
        sketches.update(sketch for sketch,_ in reports)
        if len(sketches) != 1 or pair in corners:
            raise ValueError(f'辐板圆角边 {pair} 引用不唯一或来自不同草图')
        corners[pair] = edge
    if len(corners) != 4:
        raise ValueError(f'Expected four profile corner edges; found {list(corners)}')
    return corners


def create_solid(doc, sketch, specification):
    """按原半侧轮廓生成对称厚度、四边圆角和底边侧面拔模。"""
    part = doc.Part
    thickness_parameter = part.Parameters.Item('AiCad_BaffleThickness')
    if not math.isclose(thickness_parameter.Value, specification['thickness_mm'], abs_tol=1e-9, rel_tol=0):
        raise ValueError('Baffle thickness differs from upstream profile; rebuild profile first')
    body = part.Bodies.Add()
    body.Name = '辐板'
    part.InWorkObject = body
    pad = part.ShapeFactory.AddNewPad(sketch, specification['thickness_mm'] / 2)
    pad.IsSymmetric = True
    pad.Name = '凸台.1'
    part.Relations.CreateFormula('AiCad_BaffleHalfThickness', '', pad.FirstLimit.Dimension,
                                 part.Parameters.GetNameToUseInRelation(thickness_parameter) + ' / 2')
    part.Update()
    selection = doc.Selection
    selection.Add(body)
    selection.Search('Topology.CGMEdge,sel')
    edges = [selection.Item2(i).Reference for i in range(1, selection.Count2 + 1)]
    selection.Clear()
    corners = fillet_corners(edges)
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
    frame = cad_frame.read(sketch)
    u, v = frame[3:6], frame[6:9]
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
        side = sum((center.value[i] - frame[i]) * -pulling[i] for i in range(3))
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


def assemble_and_mirror(doc, body, bindings):
    """在独立骨架Body内组入半轮圈与辐板，再沿输入镜像面整体镜像。"""
    part = doc.Part
    if set(bindings) != {'rim_path', 'mirror_name'}:
        raise ValueError('Baffle assembly requires rim_path and mirror_name')
    if any(item.Name == '方向盘骨架.Renamed' for item in part.Bodies):
        raise ValueError('Armature assembly already exists; do not replay')
    rim = resolve_object(part, bindings['rim_path'])
    previous_mirror = rim.Shapes.Item(bindings['mirror_name'])
    plane = previous_mirror.MirroringPlane
    selection = doc.Selection
    selection.Clear()
    selection.Add(previous_mirror)
    selection.Delete()
    selection.Clear()
    part.Update()
    skeleton = part.Bodies.Add()
    skeleton.Name = '方向盘骨架.Renamed'
    part.MainBody = skeleton
    part.InWorkObject = skeleton
    rim_assembly = part.ShapeFactory.AddNewAssemble(rim)
    rim_assembly.Name = 'Assemble.轮圈'
    part.UpdateObject(rim_assembly)
    part.InWorkObject = skeleton
    assembly = part.ShapeFactory.AddNewAssemble(body)
    assembly.Name = 'Assemble.辐板'
    part.Update()
    part.InWorkObject = part.MainBody
    mirror = part.ShapeFactory.AddNewMirror(plane)
    mirror.Name = '使用XOZ平面镜像轮圈实体'
    part.Update()
