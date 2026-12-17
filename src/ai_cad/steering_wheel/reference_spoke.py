"""按真实step4构造重建辐条，保留源草图、输入面关联与可编辑原生特征。"""
from ai_cad.guide_chain import same_samples, TOLERANCE, spoke_anchor_points
from . import cad_frame, spoke_extent, sketch_roles
from .inputs import resolve_object
from .native_datum import _values
from .datum import unit


def validate_locator_parameters(specification):
    """一次校验三段定位体的静态构造配置；实际拓扑在对应构造后检查。"""
    import math

    def number(value, positive=False):
        if type(value) not in (int, float) or not math.isfinite(value) or (positive and value <= 0):
            raise ValueError('Locator dimension must be finite'+(' and positive' if positive else ''))

    def coordinates(value, count=2):
        if not isinstance(value, list) or len(value) != count:
            raise ValueError('Invalid locator coordinate count')
        for component in value:
            number(component)

    def path(value):
        if not isinstance(value, list) or not value:
            raise ValueError('Explicit locator object path required')
        for segment in value:
            if (not isinstance(segment, dict) or set(segment) != {'collection','name'}
                    or segment['collection'] not in {'HybridBodies','HybridShapes','HybridSketches','AxisSystems'}
                    or not isinstance(segment['name'], str) or not segment['name']):
                raise ValueError('Invalid locator object path')

    def support(value):
        if set(value) != {'axis_path','frame_axes'} or value['frame_axes'] not in [['y','z'],['y','-x']]:
            raise ValueError('Invalid locator sketch support')
        path(value['axis_path'])

    def curves(records):
        if not isinstance(records, list) or not records:
            raise ValueError('Locator sketch elements required')
        names = set()
        for record in records:
            name = record['name']
            if not isinstance(name, str) or not name or name in names:
                raise ValueError('Locator sketch element names must be unique')
            names.add(name)
            kind = record['type']
            if kind == 'Point2D':
                coordinates(record['coordinates'])
            elif kind in ('Line2D','Circle2D'):
                coordinates(record['start']);coordinates(record['end'])
                if record['start'] == record['end']:
                    raise ValueError('Degenerate locator sketch edge')
                if type(record['ReportName']) is not int:
                    raise ValueError('Locator curve requires integer ReportName')
                if kind == 'Circle2D':
                    coordinates(record['center']);number(record['radius'], True)
            elif kind != 'Axis2D':
                raise ValueError('Unsupported locator sketch element')
        return names

    def sketch(definition, rim=False):
        records = definition['elements']
        names = curves(records)
        points = {r['name'] for r in records if r['type']=='Point2D'}
        for record in records:
            if record['type'] in ('Line2D','Circle2D'):
                if record['start_name'] not in points or record['end_name'] not in points:
                    raise ValueError('Locator curve references missing sketch point')
                if rim and record['type']=='Circle2D':
                    coordinates(record['extents'])
        available = names | ({'横向','原点'} if rim else {'横向','纵向'})
        if rim and '点.1' not in points:
            raise ValueError('Rim boundary requires its center point')
        for record in definition['constraints']:
            if (not isinstance(record['name'],str) or type(record['type']) is not int
                    or record['mode'] not in (0,1) or not isinstance(record['refs'],list)
                    or not 1 <= len(record['refs']) <= 2 or set(record['refs'])-available):
                raise ValueError('Invalid locator sketch constraint or reference')
            if 'Dimension' in record:
                number(record['Dimension'])
            for key in ('AngleSector','Orientation','Side'):
                if key in record and type(record[key]) is not int:
                    raise ValueError('Invalid locator constraint setting')

    try:
        number(specification['baffle_width_mm'], True)
        middle, baffle, rim = [specification[key] for key in ('middle','baffle','rim')]
        for spec in (middle,baffle,rim):
            support(spec['support_binding'])
            number(spec['draft']['angle_deg'])
        for spec in (middle,baffle):
            path(spec['draft']['extrude_direction_path'])
        for key in ('wall_1_mm', 'wall_2_mm'):
            number(middle[key], True)
        if baffle.get('wall_rule') != 'half_baffle_thickness' or {'wall_1_mm','wall_2_mm'} & baffle.keys():
            raise ValueError('0078 辐板段壁厚必须由当前辐板厚度派生')
        coordinates(middle['start_mm']);coordinates(middle['end_mm'])
        for key in ('position_u_mm','position_v_mm','angle_deg'):
            number(middle[key])
        number(middle['length_mm'], True)
        sketch(baffle)
        if not {'直线.1','直线.2','圆.1'}.issubset(r['name'] for r in baffle['elements']):
            raise ValueError('Baffle neutral profile construction curves missing')
        for boundary in (middle['boundary'],baffle['boundary_sources']):
            support(boundary['support_binding']);path(boundary['surface_path'])
            number(boundary['edge_clearance_mm'])
            bindings = boundary['source_edge_bindings']
            if not isinstance(bindings,list) or len(bindings)!=2:
                raise ValueError('Exactly two locator source edges required')
            for edge in bindings:
                coordinates(edge['samples_mm'],9);number(edge['length_mm'],True)
            spoke_anchor_points(bindings, boundary['anchor_endpoints'])
        boundary = middle['boundary']
        number(boundary['inner_u_mm']);number(boundary['outer_u_mm'])
        if len(boundary['lines'])!=4:
            raise ValueError('Middle boundary requires four lines')
        for line in boundary['lines']:
            coordinates(line['start']);coordinates(line['end'])
            if type(line['report']) is not int:
                raise ValueError('Middle boundary line requires integer report')
        boundary = baffle['boundary_sources']
        path(boundary['source_profile_path'])
        if not {2,3,4}.issubset(boundary['baffle_profile_reports']):
            raise ValueError('Baffle boundary requires source profile reports 2, 3 and 4')
        names = curves(boundary['curves'])
        if not {'直线.1','直线.2','直线.3','直线.4','圆.2','圆.3'}.issubset(names):
            raise ValueError('Baffle boundary construction curves missing')
        if len(rim['vertices_mm'])!=5:
            raise ValueError('Rim locator requires five vertices')
        for vertex in rim['vertices_mm']:
            coordinates(vertex)
        for key in ('top_offset_mm','bottom_offset_mm'):
            number(rim[key])
        if set(rim['profile_lines'])!={'upper_outer','lower_outer','inner','top','bottom'}:
            raise ValueError('Rim locator profile roles missing')
        for name in rim['profile_lines'].values():
            if not isinstance(name,str) or not name:
                raise ValueError('Rim profile role must name an edge')
        for key in ('source_profile_path','guide_path'):
            path(rim[key])
        for key in ('axis_path','guide_path'):
            path(rim['draft'][key])
        support(rim['boundary']['support_binding'])
        sketch(rim['boundary'],rim=True)
    except (KeyError,TypeError,AttributeError) as error:
        raise ValueError('Incomplete locator construction configuration: '+str(error)) from error


def validate_locator_inputs(doc, specification):
    """预解析三段共同消费的已有几何；不缓存跨建模修改的拓扑引用。"""
    part = doc.Part
    paths = []
    middle, baffle, rim = [specification[key] for key in ('middle','baffle','rim')]
    for spec, boundary_key in ((middle,'boundary'),(baffle,'boundary_sources'),(rim,'boundary')):
        paths.extend([spec['support_binding']['axis_path'], spec[boundary_key]['support_binding']['axis_path']])
    paths.extend([middle['draft']['extrude_direction_path'], baffle['draft']['extrude_direction_path'],
                  rim['draft']['axis_path'], rim['draft']['guide_path'], rim['guide_path'],
                  rim['source_profile_path'], baffle['boundary_sources']['source_profile_path'],
                  middle['boundary']['surface_path'], baffle['boundary_sources']['surface_path']])
    resolved = {}
    for path in paths:
        key = tuple((s['collection'],s['name']) for s in path)
        if key not in resolved:
            obj = resolve_object(part,path)
            if not part.IsUpToDate(obj):
                raise ValueError('Locator input is not up to date: '+path[-1]['name'])
            resolved[key] = obj
    for spec in (middle['boundary'],baffle['boundary_sources']):
        surface = resolved[tuple((s['collection'],s['name']) for s in spec['surface_path'])]
        _bind_surface_edges(doc,surface,spec['source_edge_bindings'])
    for path, names, reports in (
            (rim['source_profile_path'], list(rim['profile_lines'].values()), []),
            (baffle['boundary_sources']['source_profile_path'], [], baffle['boundary_sources']['baffle_profile_reports'])):
        sketch = resolved[tuple((s['collection'],s['name']) for s in path)]
        elements = [sketch.GeometricElements.Item(i) for i in range(1,sketch.GeometricElements.Count+1)]
        for name in names:
            matches = [e for e in elements if e.Name==name]
            if len(matches)!=1 or matches[0].Construction:
                raise ValueError('Locator requires one active source profile edge: '+name)
        lines = [e for e in elements if e._oleobj_.GetTypeInfo().GetDocumentation(-1)[0]=='Line2D']
        for report in reports:
            if sum(e.ReportName==report for e in lines)!=1:
                raise ValueError('Locator source profile report missing or ambiguous: '+str(report))


def create_locators(doc, parameters):
    spans = {}
    for role,blank,cut,draft in (
        ('middle',create_middle_blank,create_middle_cut,create_middle_draft),
        ('baffle',create_baffle_blank,create_baffle_cut,create_baffle_draft)):
        spec = parameters[role]
        boundary = blank(doc,spec,spans)
        cut(doc,boundary,spans)
        draft(doc,spec,spans)
    rim = parameters['rim']
    create_rim_blank(doc,rim)
    create_rim_cut(doc,rim['boundary'],spans)
    create_rim_draft(doc,rim['draft'],spans)
    return spans


def measure_locator_drafts(doc, specification):
    """读回三段双侧拔模的生效角度；仅检查请求一致性，不测区域拔模裕量。"""
    import math
    records = []
    for role, label in [('middle', '中间'), ('baffle', '辐板'), ('rim', '轮圈')]:
        body = doc.Part.Bodies.Item('辐条'+label+'段')
        expected = specification[role]['draft']['angle_deg']
        for suffix in ('', '第二侧'):
            name = '辐条'+label+'段拔模'+suffix
            actual = float(body.Shapes.Item(name).DraftDomains.Item(1).DraftAngle.Value)
            if not math.isfinite(actual) or not math.isfinite(expected):
                raise ValueError('Nonfinite locator draft angle: '+name)
            records.append({'feature': name, 'requested_deg': expected, 'actual_deg': actual,
                            'matches': math.isclose(actual, expected, rel_tol=0, abs_tol=1e-9)})
    return {'draft_parameter_mismatches': sum(not row['matches'] for row in records),
            'draft_angles': records}


def _create_positioned_sketch(doc, support, name, specification):
    """以宿主原生定位属性绑定轴系平面/原点/方向，再核对实际草图帧。"""
    from pathlib import Path
    from ai_cad import native_bridge
    part = doc.Part
    if 'plane_reference' in specification or 'frame' in specification:
        raise ValueError('Bound spoke sketch cannot also supply a frozen frame or BRep')
    binding = specification['support_binding']
    if set(binding) != {'axis_path', 'frame_axes'} or binding['frame_axes'] not in [['y','z'],['y','-x']]:
        raise ValueError('Unsupported spoke support binding')
    axis = resolve_object(part, binding['axis_path'])
    if not part.IsUpToDate(axis):
        raise ValueError('Spoke axis is not up to date')
    origin = _values(axis, 'GetOrigin', 3)
    x, y, z = [unit(_values(axis, method, 3)) for method in ('GetXAxis','GetYAxis','GetZAxis')]
    plane = 'YZ' if binding['frame_axes']==['y','z'] else 'XY'
    expected = origin+y+(z if plane=='YZ' else [-v for v in x])
    sketch = support.HybridSketches.Add(part.CreateReferenceFromObject(part.OriginElements.PlaneXY))
    sketch.Name = name
    native_bridge.position_sketch(doc, Path(doc.FullName).with_suffix('.position')/name,
                                  sketch=name,axis=axis.Name,plane=plane)
    actual = cad_frame.read(sketch)
    if any(abs(a-b)>1e-7 for a,b in zip(expected,actual)):
        raise ValueError('Native spoke sketch frame disagrees with current axis')
    return sketch


def assemble_spokes(doc):
    """按step4五个Assemble的顺序组合辐条，并插入主Body既有镜像之前。"""
    part = doc.Part
    main = part.MainBody
    if any(part.Bodies.Item(i).Name == '辐条' for i in range(1, part.Bodies.Count+1)):
        raise ValueError('Spoke assembly already exists; inspect prior result before replay')
    mirror = main.Shapes.Item('使用XOZ平面镜像轮圈实体')
    insertion = main.Shapes.Item('Assemble.辐板')
    names = ['辐条轮圈段', '辐条中间段', '辐条辐板段',
             '辐条轮圈段与中间段之间的桥接封闭段', '辐条辐板段与中间段之间的桥接封闭段']
    bodies = [part.Bodies.Item(name) for name in names]
    if any(not part.IsUpToDate(body) for body in bodies):
        raise ValueError('Spoke assembly requires updated locator and bridge bodies')
    # 全部已有输入可用后再停用镜像；动态组合失败仍由工作副本恢复处理。
    part.Inactivate(mirror)
    spoke = part.Bodies.Add()
    spoke.Name = '辐条'
    for name, body in zip(names, bodies):
        part.InWorkObject = spoke
        operation = part.ShapeFactory.AddNewAssemble(body)
        operation.Name = 'Assemble.' + name
        part.UpdateObject(operation)
    part.InWorkObject = insertion
    assembly = part.ShapeFactory.AddNewAssemble(spoke)
    assembly.Name = 'Assemble.辐条'
    part.UpdateObject(assembly)
    part.Activate(mirror)
    part.Update()
    part.InWorkObject = mirror
    return spoke


def create_rim_draft(doc, specification, spans):
    """沿源中性扫掠面，以两个标准Draft完成轮圈段两侧拔模。"""
    import math
    import re
    import pythoncom
    import win32com.client
    part = doc.Part
    body = part.Bodies.Item('辐条轮圈段')
    surface = create_rim_neutral(doc, specification, spans)
    neutral = part.CreateReferenceFromObject(surface)
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    line = support.HybridShapes.Item('辐条轮圈段中性线')
    def coordinates(obj, method, count):
        values = win32com.client.VARIANT(
            pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0] * count)
        obj._oleobj_.Invoke(obj._oleobj_.GetIDsOfNames(method), 0, 1, 0, values)
        return list(values.value)
    origin = coordinates(line, 'GetOrigin', 3)
    u = coordinates(line, 'GetDirection', 3)
    guide = resolve_object(part, specification['guide_path'])
    spa = doc.GetWorkbench('SPAWorkbench')
    samples = coordinates(spa.GetMeasurable(part.CreateReferenceFromObject(guide)), 'GetPointsOnCurve', 9)
    v = [samples[i+6]-samples[i] for i in range(3)]
    normal = [u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]]
    length = math.sqrt(sum(value*value for value in normal))
    normal = [value/length for value in normal]
    axis = resolve_object(part, specification['axis_path'])
    pulling = [-value for value in unit(_values(axis, 'GetZAxis', 3))]
    if sum(normal[i]*pulling[i] for i in range(3)) > 0:
        normal = [-value for value in normal]
    # 用引导线端点弦与中性线拟合选侧方向；不据此声称扫掠面严格为平面。
    # 真正拔模支撑仍为扫掠面，输出必须独立与源件形状对照。
    selection = doc.Selection
    empty = part.CreateReferenceFromName('')
    for side in range(2):
        selection.Clear()
        selection.Add(body)
        selection.Search('Topology.CGMFace,sel')
        references = [selection.Item2(i).Reference for i in range(1, selection.Count2 + 1)]
        selection.Clear()
        faces = []
        for reference in references:
            if not re.search(r'Face:\(Brp:\(Pad\.\d+;0:\(Brp:\(Sketch\.\d+;[24]\)\)', reference.DisplayName):
                continue
            if side:
                center = coordinates(spa.GetMeasurable(reference), 'GetCOG', 3)
                if sum((center[i]-origin[i])*normal[i] for i in range(3)) <= 0:
                    continue
            faces.append(reference)
        if len(faces) != 2:
            raise ValueError(f'Expected two rim locator draft faces on side {side + 1}')
        part.InWorkObject = body
        draft = part.ShapeFactory.AddNewDraft(faces[0], empty, 0, empty,
            *[value*(-1 if side else 1) for value in pulling], 0, specification['angle_deg'], 0)
        domain = draft.DraftDomains.Item(1)
        domain.AddFaceToDraft(faces[1])
        domain.NeutralElement = neutral
        draft.PartingElement = neutral
        draft.Name = '辐条轮圈段拔模' + ('第二侧' if side else '')
        part.Update()
    return body


def create_rim_neutral(doc, specification, spans):
    """引用轮圈段外侧折点和草图横轴，沿原引导线重建中性扫掠面。"""
    part = doc.Part
    work = part.HybridBodies.Item('工作界面')
    support = work.HybridBodies.Item('4.辐条结构创建')
    sketch = support.HybridSketches.Item('轮圈段草绘图')
    # 草图Point2D可测量但未必可作三维线支撑；使用实际拓扑顶点保留关联。
    # 自动编号和Cf版本由当前模型给出，不手工拼接原阶段件的BRep字符串。
    import re
    selection = doc.Selection
    selection.Clear()
    selection.Add(sketch)
    selection.Search('Topology.CGMVertex,sel')
    vertices = []
    for i in range(1, selection.Count2 + 1):
        reference = selection.Item2(i).Reference
        reports = re.findall(r'Face:\(Brp:\(Sketch\.\d+;(\d+)\)', reference.DisplayName)
        if sorted(reports) == ['2', '3']:
            vertices.append(reference)
    selection.Clear()
    if len(vertices) != 1:
        raise ValueError('Expected one native rim profile vertex joining edges 2 and 3')
    point = vertices[0]
    direction = part.HybridShapeFactory.AddNewDirection(
        part.CreateReferenceFromObject(sketch.GeometricElements.Item(1).HorizontalReference))
    anchor = _values(doc.GetWorkbench('SPAWorkbench').GetMeasurable(point),'GetPoint',3)
    extent = spoke_extent.span(doc, sketch, (anchor,cad_frame.read(sketch)[3:6]), 'rim_neutral', spans)
    line = part.HybridShapeFactory.AddNewLinePtDir(
        point, direction, -extent, extent, False)
    line.Name = '辐条轮圈段中性线'
    support.AppendHybridShape(line)
    part.UpdateObject(line)
    guide = part.CreateReferenceFromObject(resolve_object(part, specification['guide_path']))
    sweep = part.HybridShapeFactory.AddNewSweepExplicit(part.CreateReferenceFromObject(line), guide)
    sweep.Name = '辐条轮圈段中性面'
    support.AppendHybridShape(sweep)
    part.UpdateObject(sweep)
    return sweep


def create_rim_cut(doc, specification, spans):
    """重建原件±15°、R150/R200扇环边界，并以保留域求交切除Rib。"""
    part = doc.Part
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    sketch = _create_positioned_sketch(doc, support, '轮圈段边界草绘图', specification)
    drawing = sketch.OpenEdition()
    ref = part.CreateReferenceFromObject
    try:
        objects = {}
        for element in specification['elements']:
            if element['type'] == 'Point2D':
                objects[element['name']] = drawing.CreatePoint(*element['coordinates'])
        for element in specification['elements']:
            if element['type'] == 'Line2D':
                curve = drawing.CreateLine(*element['start'], *element['end'])
            elif element['type'] == 'Circle2D':
                curve = drawing.CreateCircle(*element['center'], element['radius'], *element['extents'])
                curve.CenterPoint = objects['点.1']
            else:
                continue
            curve.StartPoint, curve.EndPoint = objects[element['start_name']], objects[element['end_name']]
            curve.ReportName = element['ReportName']
            objects[element['name']] = curve
        axes = sketch.GeometricElements.Item(1)
        objects['横向'] = axes.HorizontalReference
        constraints = sketch.Constraints
        constraints.AddBiEltCst(2, ref(objects['点.1']), ref(axes.HorizontalReference))
        constraints.AddBiEltCst(2, ref(objects['点.1']), ref(axes.VerticalReference))
        for record in specification['constraints']:
            if record['name'] in ['相合.444', '相合.445']:
                continue
            references = [ref(objects['点.1' if name == '原点' else name]) for name in record['refs']]
            if len(references) == 1:
                constraint = constraints.AddMonoEltCst(record['type'], *references)
            else:
                constraint = constraints.AddBiEltCst(record['type'], *references)
            constraint.Name = record['name']
            for key in ['AngleSector', 'Orientation', 'Side']:
                if key in record:
                    setattr(constraint, key, record[key])
            if 'Dimension' in record:
                constraint.Dimension.Value = record['Dimension']
    finally:
        sketch.CloseEdition()
    part.Update()
    depth = spoke_extent.span(doc, part.Bodies.Item('辐条轮圈段'), spoke_extent.normal(sketch), 'rim_retention', spans)
    retained = part.Bodies.Add()
    retained.Name = '轮圈段保留域'
    part.InWorkObject = retained
    pad = part.ShapeFactory.AddNewPad(sketch, depth)
    pad.Name = '轮圈段边界保留域'
    pad.DirectionOrientation = 0
    part.Update()
    body = part.Bodies.Item('辐条轮圈段')
    part.InWorkObject = body
    intersection = part.ShapeFactory.AddNewIntersect(retained)
    intersection.Name = '轮圈段边界保留'
    part.Update()
    return body


def create_rim_blank(doc, specification):
    """关联本运行9点截面边，按上下偏移闭合轮廓并沿本运行引导线创建Rib。"""
    part = doc.Part
    source = resolve_object(part, specification['source_profile_path'])
    bindings = specification['profile_lines']
    if set(bindings) != {'upper_outer', 'lower_outer', 'inner', 'top', 'bottom'}:
        raise ValueError('Rim locator requires five named profile roles')
    source_lines = {}
    for role, name in bindings.items():
        matches = [source.GeometricElements.Item(i) for i in range(1, source.GeometricElements.Count+1)
                   if source.GeometricElements.Item(i).Name == name]
        if len(matches) != 1 or matches[0].Construction:
            raise ValueError('Expected one non-construction profile edge: '+role)
        source_lines[role] = matches[0]
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    sketch = _create_positioned_sketch(doc, support, '轮圈段草绘图', specification)
    drawing = sketch.OpenEdition()
    ref = part.CreateReferenceFromObject
    try:
        projections = {}
        for report in bindings:
            projected = drawing.CreateProjection(ref(source_lines[report]))
            projected.Construction = True
            projections[report] = projected
        vertices = [drawing.CreatePoint(*xy) for xy in specification['vertices_mm']]
        lines = []
        for i, xy in enumerate(specification['vertices_mm']):
            line = drawing.CreateLine(*xy, *specification['vertices_mm'][(i + 1) % 5])
            line.StartPoint, line.EndPoint = vertices[i], vertices[(i + 1) % 5]
            line.ReportName = i + 1
            lines.append(line)
        constraints = sketch.Constraints
        # 用关联端点表达原件三条裁剪/延伸后的投影边。
        for index, report in [(1, 'upper_outer'), (2, 'lower_outer'), (4, 'inner')]:
            for point in [lines[index].StartPoint, lines[index].EndPoint]:
                constraints.AddBiEltCst(2, ref(point), ref(projections[report]))
        horizontal = sketch.GeometricElements.Item(1).HorizontalReference
        for index, report, value in [(0, 'top', specification['top_offset_mm']),
                                     (3, 'bottom', specification['bottom_offset_mm'])]:
            constraints.AddBiEltCst(8, ref(lines[index]), ref(horizontal))
            constraints.AddBiEltCst(1, ref(projections[report]), ref(lines[index])).Dimension.Value = value
    finally:
        sketch.CloseEdition()
    part.Update()
    body = part.Bodies.Add()
    body.Name = '辐条轮圈段'
    part.InWorkObject = body
    guide = resolve_object(part, specification['guide_path'])
    rib = part.ShapeFactory.AddNewRibFromRef(ref(sketch), ref(guide))
    rib.Name = '肋.4'
    part.Update()
    return body


def create_baffle_draft(doc, specification, spans):
    """依据源线圆中性轮廓选取两侧四张面，生成两个标准拔模特征。"""
    import math
    import re
    import pythoncom
    import win32com.client
    part = doc.Part
    body = part.Bodies.Item('辐条辐板段')
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    frame = cad_frame.read(support.HybridSketches.Item('辐板段草绘图'))
    definition = specification['draft']
    direction = part.HybridShapeFactory.AddNewDirection(
        part.CreateReferenceFromObject(resolve_object(part, definition['extrude_direction_path'])))
    profile = support.HybridSketches.Item('辐板段草绘图')
    extent = spoke_extent.support_span(doc, body, profile, direction, 'baffle_neutral', spans)
    surface = part.HybridShapeFactory.AddNewExtrude(
        part.CreateReferenceFromObject(support.HybridSketches.Item('辐板段草绘图')),
        extent, extent, direction)
    surface.Name = '辐条辐板段中性面'
    support.AppendHybridShape(surface)
    part.UpdateObject(surface)
    neutral = part.CreateReferenceFromObject(surface)
    records = {record['name']: record for record in specification['elements']}
    slanted, arc, horizontal = records['直线.1'], records['圆.1'], records['直线.2']
    selection = doc.Selection
    empty = part.CreateReferenceFromName('')
    for side in range(2):
        selection.Clear()
        selection.Add(body)
        selection.Search('Topology.CGMFace,sel')
        references = [selection.Item2(i).Reference for i in range(1, selection.Count2 + 1)]
        selection.Clear()
        faces = []
        for reference in references:
            if not re.search(r'Face:\(Brp:\(Pad\.\d+;0:\(Brp:\(Sketch\.\d+;(5|9|12|13)\)\)', reference.DisplayName):
                continue
            if side:
                center = win32com.client.VARIANT(
                    pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0] * 3)
                measured = doc.GetWorkbench('SPAWorkbench').GetMeasurable(reference)
                measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames('GetCOG'), 0, 1, 0, center)
                coordinate = sum((center.value[i]-frame[i])*frame[i+3] for i in range(3))
                height = sum((center.value[i]-frame[i])*frame[i+6] for i in range(3))
                # 对源中性线分段求高度，避免将圆弧段误当成平面。
                if coordinate < slanted['end'][0]:
                    start, end = slanted['start'], slanted['end']
                    neutral_height = start[1] + (coordinate-start[0])*(end[1]-start[1])/(end[0]-start[0])
                elif coordinate > horizontal['start'][0]:
                    neutral_height = horizontal['start'][1]
                else:
                    neutral_height = arc['center'][1] - math.sqrt(
                        max(0., arc['radius']**2-(coordinate-arc['center'][0])**2))
                if height <= neutral_height:
                    continue
            faces.append(reference)
        if len(faces) != 4:
            raise ValueError(f'Expected four baffle-side locator draft faces on side {side + 1}')
        part.InWorkObject = body
        axis = resolve_object(part, specification['support_binding']['axis_path'])
        pulling = [value*(1 if side else -1) for value in unit(_values(axis,'GetZAxis',3))]
        draft = part.ShapeFactory.AddNewDraft(faces[0], empty, 0, empty,
                                             *pulling, 0, definition['angle_deg'], 0)
        domain = draft.DraftDomains.Item(1)
        for face in faces[1:]:
            domain.AddFaceToDraft(face)
        domain.NeutralElement = neutral
        draft.PartingElement = neutral
        draft.Name = '辐条辐板段拔模' + ('第二侧' if side else '')
        part.Update()
    return body


def create_baffle_boundary(doc, specification):
    """按A面间距和辐板草图关联重建切除轮廓；裁剪投影用约束线段表达。"""
    import math
    part = doc.Part
    source = resolve_object(part, specification['source_profile_path'])
    source_lines = {}
    for i in range(1, source.GeometricElements.Count + 1):
        element = source.GeometricElements.Item(i)
        if element._oleobj_.GetTypeInfo().GetDocumentation(-1)[0] == 'Line2D':
            source_lines[element.ReportName] = element
    if 'a_face_pairs' in specification:
        raise ValueError('legacy face IDs are unsupported')
    a_references = _bind_surface_edges(doc, resolve_object(part, specification['surface_path']), specification['source_edge_bindings'])
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    sketch = _create_positioned_sketch(doc, support, '辐板段边界草绘图', specification)
    drawing = sketch.OpenEdition()
    ref = part.CreateReferenceFromObject
    try:
        projections = {}
        for report in specification['baffle_profile_reports']:
            projected = drawing.CreateProjection(ref(source_lines[report]))
            projected.Construction = True
            projections[report] = projected
        for reference in a_references:
            drawing.CreateProjection(reference).Construction = True
        anchors = _projected_edge_anchors(sketch, specification)
        # 共享端点保持闭合；以下初值来自原件，约束负责后续关联更新。
        points = {}
        def vertex(xy):
            key = tuple(round(value, 7) for value in xy)
            if key not in points:
                points[key] = drawing.CreatePoint(*xy)
            return points[key]
        curves = {}
        for record in specification['curves']:
            start, end = record['start'], record['end']
            if record['type'] == 'Line2D':
                curve = drawing.CreateLine(*start, *end)
            else:
                center = record['center']
                first, last = [math.atan2(pt[1]-center[1], pt[0]-center[0]) for pt in [start, end]]
                if (last-first) % (2*math.pi) > math.pi:
                    start, end = end, start
                    first, last = last, first
                if last <= first:
                    last += 2*math.pi
                curve = drawing.CreateCircle(*center, record['radius'], first, last)
            curve.StartPoint, curve.EndPoint = vertex(start), vertex(end)
            curve.ReportName = record['ReportName']
            curves[record['name']] = curve
        segments = [
            (3, [-60., 20.803051231185556], [-60., 28.08904994000474]),
            (2, [-60., 28.08904994000474], [-40., 42.41719170075924]),
            (4, [-40., -65.7970015600982], [-60., -51.58530347311371]),
            (3, [-60., -51.58530347311371], [-60., -37.03573568772542])]
        constraints = sketch.Constraints
        for index, (report, start, end) in enumerate(segments):
            line = drawing.CreateLine(*start, *end)
            line.StartPoint, line.EndPoint = vertex(start), vertex(end)
            line.ReportName = 11 + index
            for point in [line.StartPoint, line.EndPoint]:
                constraints.AddBiEltCst(2, ref(point), ref(projections[report]))
        axes = sketch.GeometricElements.Item(1)
        for name, key, width in sketch_roles.VERTICALS:
            constraints.AddBiEltCst(8, ref(curves[name]), ref(axes.VerticalReference))
            offset = constraints.AddBiEltCst(1, ref(curves[name]), ref(axes.VerticalReference))
            offset.Name = key
            offset.Dimension.Value = width
        for (name, key, degrees), (sector, orientation, anchor) in zip(
                sketch_roles.SLOPES, [(3, 0, anchors[0]), (1, 1, anchors[1])], strict=True):
            angle = constraints.AddBiEltCst(6, ref(curves[name]), ref(axes.HorizontalReference))
            angle.Name = key
            angle.AngleSector, angle.Orientation = sector, orientation
            angle.Dimension.Value = degrees
            constraints.AddBiEltCst(1, ref(anchor), ref(curves[name])).Dimension.Value = specification['edge_clearance_mm']
        for name, line, key, radius in sketch_roles.RADII:
            size = constraints.AddMonoEltCst(14, ref(curves[name]))
            size.Name = key
            size.Dimension.Value = radius
            constraints.AddBiEltCst(4, ref(curves[name]), ref(curves[line]))
            constraints.AddBiEltCst(4, ref(curves[name]), ref(projections[3]))
        measurement = constraints.AddBiEltCst(1, ref(curves['直线.1']), ref(axes.Origin))
        measurement.Name = '偏移.479'
        measurement.Mode = 1
    finally:
        sketch.CloseEdition()
    part.Update()
    return sketch


def create_baffle_cut(doc, sketch, spans):
    """以关联闭合轮廓的保留域求交，复现源件轮廓外侧切除。"""
    part = doc.Part
    depth = spoke_extent.span(doc, part.Bodies.Item('辐条辐板段'), spoke_extent.normal(sketch), 'baffle_retention', spans)
    retained = part.Bodies.Add()
    retained.Name = '辐板段保留域'
    part.InWorkObject = retained
    pad = part.ShapeFactory.AddNewPad(sketch, depth)
    pad.Name = '辐板段边界保留域'
    pad.DirectionOrientation = 0
    part.Update()
    body = part.Bodies.Item('辐条辐板段')
    part.InWorkObject = body
    intersection = part.ShapeFactory.AddNewIntersect(retained)
    intersection.Name = '辐板段边界保留'
    part.Update()
    return body


def generated_baffle_body(doc):
    selection = doc.Selection
    selection.Clear()
    try:
        selection.Search('Name=辐板,all')
        matches = [selection.Item2(i).Value for i in range(1,selection.Count2+1)
                   if selection.Item2(i).Value._oleobj_.GetTypeInfo().GetDocumentation(-1)[0]=='Body']
    finally:
        selection.Clear()
    if len(matches)!=1:raise ValueError('Expected one generated baffle Body')
    return matches[0]


def update_baffle_width(doc, width_mm=60.0, *, approved=None):
    """落实源step4辐板宽度、圆角选边及拔模选面变更。"""
    import re
    import math
    import pythoncom
    import win32com.client
    if type(width_mm) not in (int, float) or not math.isfinite(width_mm) or width_mm <= 0:
        raise ValueError('Baffle width must be positive finite millimetres')
    part = doc.Part
    sketch = part.HybridBodies.Item('工作界面').HybridBodies.Item(
        '2.辐板结构创建').HybridSketches.Item('辐板草绘面')
    # 仅接受当前生成件的语义名称；历史测试件不作为备用输入。
    width_constraints = [sketch.Constraints.Item(i) for i in range(1, sketch.Constraints.Count + 1)
                         if sketch.Constraints.Item(i).Name == '辐板宽度']
    if len(width_constraints) != 1:
        raise ValueError('Expected one bound baffle width constraint')
    if approved is not None:
        if (not math.isclose(width_constraints[0].Dimension.Value,approved['before_mm'],abs_tol=1e-6,rel_tol=0)
                or width_mm != approved['after_mm']):
            raise ValueError('当前辐板宽度或目标值与确认报告不符')
    body = generated_baffle_body(doc)
    fillet = body.Shapes.Item('辐板边缘倒圆角')
    edges = [fillet.ObjectsToFillet.Item(i)
             for i in range(1, fillet.ObjectsToFillet.Count + 1)]
    # 从本轮圆角引用识别原生Pad/Sketch，不能沿用原件的自动编号。
    native_ids = set()
    for edge in edges:
        native_ids.update(re.findall(r'Brp:\((Pad\.\d+);0:\(Brp:\((Sketch\.\d+);', edge.DisplayName))
    if len(native_ids) != 1:
        raise ValueError('Expected one native baffle Pad/Sketch identity')
    pad_id, sketch_id = native_ids.pop()
    # 扩大拔模面域时沿用本轮两侧角度，不能静默覆盖上游已批准参数。
    draft_angles = {body.Shapes.Item(i).Name: body.Shapes.Item(i).DraftDomains.Item(1).DraftAngle.Value
                    for i in range(1, body.Shapes.Count + 1)
                    if body.Shapes.Item(i).Name in {'辐板拔模', '辐板拔模第二侧'}}
    first_angle = draft_angles['辐板拔模']
    second_angle = draft_angles['辐板拔模第二侧']
    # 在既有双侧Draft上追加面不会可靠地更新第二侧，重建为两个标准Draft。
    mirror = part.MainBody.Shapes.Item('使用XOZ平面镜像轮圈实体')
    neutral = part.CreateReferenceFromObject(part.HybridBodies.Item('工作界面').HybridBodies.Item(
        '2.辐板结构创建').HybridShapes.Item('辐板中性面'))
    plane_data = win32com.client.VARIANT(
        pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0] * 9)
    spa = doc.GetWorkbench('SPAWorkbench')
    measured_plane = spa.GetMeasurable(neutral)
    measured_plane._oleobj_.Invoke(measured_plane._oleobj_.GetIDsOfNames('GetPlane'), 0, 1, 0, plane_data)
    origin, u, v = plane_data.value[:3], plane_data.value[3:6], plane_data.value[6:9]
    pulling = [-(u[1]*v[2]-u[2]*v[1]), -(u[2]*v[0]-u[0]*v[2]), -(u[0]*v[1]-u[1]*v[0])]
    # 既有引用和中性面测量全部可用后，才开始修改工作副本。
    if not all(math.isfinite(v) for v in [first_angle, second_angle, *plane_data.value]):
        raise ValueError('Nonfinite baffle draft support or angle')
    width_constraints[0].Dimension.Value = width_mm
    # step4取消竖边两端的圆角，保留上横边/下横边与斜边交接的圆角。
    for edge in edges:
        if f'{sketch_id};3)' in edge.DisplayName:
            fillet.WithdrawObjectToFillet(edge)
    part.Inactivate(mirror)
    selection = doc.Selection
    for i in range(body.Shapes.Count, 0, -1):
        feature = body.Shapes.Item(i)
        if feature.Name in ['辐板拔模', '辐板拔模第二侧']:
            selection.Clear()
            selection.Add(feature)
            selection.Delete()
    selection.Clear()
    part.Update()
    empty = part.CreateReferenceFromName('')
    suffix = ';WithTemporaryBody;WithoutBuildError;WithSelectingFeatureSupport;MFBRepVersion_CXR15)'
    for side in range(2):
        faces = []
        if side == 0:
            for report in [5, 2, 3]:
                faces.append(part.CreateReferenceFromBRepName(
                    f'RSur:(Face:(Brp:({pad_id};0:(Brp:({sketch_id};{report})));None:();Cf11:())' + suffix, fillet))
        else:
            selection.Add(body)
            selection.Search('Topology.CGMFace,sel')
            references = [selection.Item2(i).Reference for i in range(1, selection.Count2 + 1)]
            selection.Clear()
            for reference in references:
                if not re.search(rf'Face:\(Brp:\({re.escape(pad_id)};0:\(Brp:\({re.escape(sketch_id)};[235]\)\)', reference.DisplayName):
                    continue
                center = win32com.client.VARIANT(
                    pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0] * 3)
                measured = spa.GetMeasurable(reference)
                measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames('GetCOG'), 0, 1, 0, center)
                if sum((center.value[i]-origin[i]) * -pulling[i] for i in range(3)) <= 0:
                    continue
                # 已组合Body的选择引用带主Body上下文，重新绑定到第一侧Draft。
                name = re.split(r';[^;]*_ResultOUT;', reference.DisplayName.replace('Selection_', ''))[0]
                faces.append(part.CreateReferenceFromBRepName(name + suffix, body.Shapes.Item('辐板拔模')))
        if len(faces) != 3:
            raise ValueError(f'Expected three baffle draft faces on side {side + 1}')
        part.InWorkObject = body
        draft = part.ShapeFactory.AddNewDraft(faces[0], empty, 0, empty,
            *[value * (-1 if side else 1) for value in pulling], 0, [first_angle, second_angle][side], 0)
        domain = draft.DraftDomains.Item(1)
        for face in faces[1:]:
            domain.AddFaceToDraft(face)
        domain.NeutralElement = neutral
        draft.PartingElement = neutral
        draft.Name = '辐板拔模' + ('第二侧' if side else '')
        part.Update()
    part.Activate(mirror)
    part.Update()
    return sketch


def _pad_walls(part, pad):
    parameters = part.Parameters.SubList(pad, True)
    for suffix in ('厚薄 1', '厚薄 2'):
        matches = [parameters.Item(i) for i in range(1, parameters.Count + 1)
                   if parameters.Item(i).Name.endswith('\\' + suffix)]
        if len(matches) != 1:
            raise ValueError('薄壁参数不唯一 ' + suffix)
        yield matches[0]


def read_locator_walls(doc, specification):
    import math
    part = doc.Part
    thickness = float(part.Parameters.Item('AiCad_BaffleThickness').Value)
    expected = specification['baffle']['expected_thickness_mm']
    if not math.isclose(thickness, expected, rel_tol=0, abs_tol=1e-6):
        raise ValueError('0078 上游辐板厚度与任务不符')
    result = {}
    for role, name, pad_name in [('baffle','辐条辐板段','凸台.3'), ('middle','辐条中间段','凸台.2')]:
        pad = part.Bodies.Item(name).Shapes.Item(pad_name)
        readings = []
        for side, wall in enumerate(_pad_walls(part, pad), 1):
            value = float(wall.Value)
            target = thickness/2 if role == 'baffle' else specification[role][f'wall_{side}_mm']
            if role == 'baffle' and getattr(wall.OptionalRelation, 'Name', None) != 'AiCad_SpokeBaffleWall'+str(side):
                raise ValueError('0078 壁厚公式缺失或引用不符')
            if not math.isclose(value, target, rel_tol=0, abs_tol=1e-6):
                raise ValueError(name + '壁厚读回不符')
            readings.append(value)
        result[role] = readings
    return result


def _neutral_offset(part):
    plane = part.HybridBodies.Item('工作界面').HybridBodies.Item(
        '2.辐板结构创建').HybridShapes.Item('辐板中性面')
    offset = plane.Offset
    if (not part.IsUpToDate(plane) or
            getattr(offset.OptionalRelation,'Name',None)!='AiCad_BaffleNeutralOffset'):
        raise ValueError('0057 缺少本次辐板中性面关联')
    return offset


def link_locator_height(part, sketch):
    """F20 图 1-a。水平段直接引用 17 的中性面偏置，不重复加半厚。"""
    constraint = sketch.Constraints.Item('偏移.437')
    if constraint.Mode != 0:
        raise ValueError('0057 偏移.437 必须是驱动尺寸')
    expression = part.Parameters.GetNameToUseInRelation(_neutral_offset(part))
    part.Relations.CreateFormula('AiCad_SpokeNeutralHeight','',constraint.Dimension,expression)
    part.Update()
    return locator_height(part,sketch)


def locator_height(part, sketch=None):
    import math
    if sketch is None:
        sketch = part.HybridBodies.Item('工作界面').HybridBodies.Item(
            '4.辐条结构创建').HybridSketches.Item('辐板段草绘图')
    dim = sketch.Constraints.Item('偏移.437')
    actual = float(dim.Dimension.Value)
    neutral = float(_neutral_offset(part).Value)
    expected = (float(part.Parameters.Item('AiCad_BaffleBottomReserve').Value)
                +float(part.Parameters.Item('AiCad_BaffleThickness').Value)/2)
    if (dim.Status!=0 or dim.Mode!=0 or not part.IsUpToDate(sketch)
            or getattr(dim.Dimension.OptionalRelation,'Name',None)!='AiCad_SpokeNeutralHeight'
            or not all(math.isfinite(v) and abs(v-expected)<=1e-6 for v in (neutral,actual))):
        raise ValueError('0057 水平段高度与本件辐板中性面不一致')
    return actual


def create_baffle_blank(doc, specification, spans):
    """按原件线圆相切轮廓和十一约束创建辐板侧定位段薄壁坯体。"""
    import math
    part = doc.Part
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    height = float(_neutral_offset(part).Value)
    sketch = _create_positioned_sketch(doc, support, '辐板段草绘图', specification)
    drawing = sketch.OpenEdition()
    try:
        objects = {}
        for element in specification['elements']:
            if element['type'] == 'Point2D':
                point = drawing.CreatePoint(*element['coordinates'])
                point.Construction = True
                objects[element['name']] = point
        for element in specification['elements']:
            if element['type'] == 'Line2D':
                curve = drawing.CreateLine(*element['start'], *element['end'])
            elif element['type'] == 'Circle2D':
                center = element['center']
                angles = [math.atan2(point[1]-center[1], point[0]-center[0])
                          for point in [element['start'], element['end']]]
                if angles[1] <= angles[0]:
                    angles[1] += 2 * math.pi
                curve = drawing.CreateCircle(*center, element['radius'], *angles)
            else:
                continue
            curve.StartPoint = objects[element['start_name']]
            curve.EndPoint = objects[element['end_name']]
            curve.ReportName = element['ReportName']
            objects[element['name']] = curve
        axes = sketch.GeometricElements.Item(1)
        objects.update({'横向': axes.HorizontalReference, '纵向': axes.VerticalReference})
        ref = part.CreateReferenceFromObject
        for record in specification['constraints']:
            references = [ref(objects[name]) for name in record['refs']]
            if len(references) == 1:
                constraint = sketch.Constraints.AddMonoEltCst(record['type'], references[0])
            else:
                constraint = sketch.Constraints.AddBiEltCst(record['type'], *references)
            constraint.Name = record['name']
            constraint.Mode = record['mode']
            for property_name in ['Orientation', 'Side', 'AngleSector']:
                if property_name in record:
                    setattr(constraint, property_name, record[property_name])
            if 'Dimension' in record and record['mode'] == 0:
                constraint.Dimension.Value = height if record['name']=='偏移.437' else record['Dimension']
    finally:
        sketch.CloseEdition()
    link_locator_height(part,sketch)
    boundary = create_baffle_boundary(doc, specification['boundary_sources'])
    half_length = spoke_extent.span(doc, boundary, spoke_extent.normal(sketch), 'baffle_blank', spans)
    body = part.Bodies.Add()
    body.Name = '辐条辐板段'
    part.InWorkObject = body
    pad = part.ShapeFactory.AddNewPad(sketch, half_length)
    pad.Name = '凸台.3'
    pad.IsThin = True
    pad.IsSymmetric = True
    thickness = part.Parameters.Item('AiCad_BaffleThickness')
    expression = part.Parameters.GetNameToUseInRelation(thickness) + ' / 2'
    for side, wall in enumerate(_pad_walls(part, pad), 1):
        part.Relations.CreateFormula('AiCad_SpokeBaffleWall' + str(side), '', wall, expression)
    part.Update()
    return boundary


def create_middle_blank(doc, specification, spans):
    """保留源轴系引用及五个草图约束，不将最终定位体复制为结果体。"""
    part = doc.Part
    support = part.HybridBodies.Item('工作界面').HybridBodies.Add()
    support.Name = '4.辐条结构创建'
    sketch = _create_positioned_sketch(doc, support, '中间段草绘图', specification)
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
                (line.EndPoint, vertical, '偏移.429', None, 1)]:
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
    boundary = create_middle_boundary(doc, specification['boundary'])
    half_length = spoke_extent.span(doc, boundary, spoke_extent.normal(sketch), 'middle_blank', spans)
    body = part.Bodies.Add()
    body.Name = '辐条中间段'
    part.InWorkObject = body
    pad = part.ShapeFactory.AddNewPad(sketch, half_length)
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
    return boundary


def _bind_surface_edges(doc, surface, bindings):
    """按完整几何签名唯一绑定当前输入边，返回真实关联引用。"""
    from .rim_guides import _topology
    edges = _topology(doc, surface, 'CGMEdge')
    # 签名识别固定版本输入；构造仍引用实际边，不能以坐标线代替关联投影。
    # 同一顶点有多条邻边，因此核对首/中/末三点及长度，不采用最近边。
    if len(bindings) != 2:
        raise ValueError('Exactly two current-input edge bindings required; legacy face IDs are unsupported')
    candidates = [[] for _ in bindings]
    spa = doc.GetWorkbench('SPAWorkbench')
    for edge in edges:
        measured = spa.GetMeasurable(edge)
        samples = _values(measured, 'GetPointsOnCurve', 9)
        for index, binding in enumerate(bindings):
            if same_samples(samples, binding['samples_mm']) and abs(measured.Length-binding['length_mm']) <= TOLERANCE:
                candidates[index].append(edge)
    if any(len(matches) != 1 for matches in candidates):
        raise ValueError('Source A-face edge binding is missing or ambiguous: '+str([len(m) for m in candidates]))
    references = [matches[0] for matches in candidates]
    if references[0].DisplayName == references[1].DisplayName:
        raise ValueError('Boundary requires two distinct A-face edges')
    return references


def _projected_edge_anchors(sketch, specification):
    """将已唯一匹配的源边端点投到当前草图，返回关联投影点供间距约束使用。"""
    import math
    if 'anchor_uv_mm' in specification or 'a_anchor_uv_mm' in specification:
        raise ValueError('Frozen anchor coordinates are unsupported; select source edge endpoints')
    points = spoke_anchor_points(specification['source_edge_bindings'], specification['anchor_endpoints'])
    frame = cad_frame.read(sketch)
    projected = []
    for i in range(1, sketch.GeometricElements.Count + 1):
        obj = sketch.GeometricElements.Item(i)
        if obj._oleobj_.GetTypeInfo().GetDocumentation(-1)[0] == 'Point2D':
            projected.append((_values(obj, 'GetCoordinates', 2), obj))
    anchors = []
    for point in points:
        delta = [point[i] - frame[i] for i in range(3)]
        expected = [sum(delta[i]*frame[offset+i] for i in range(3)) for offset in (3, 6)]
        matches = [point for xy, point in projected if math.dist(xy, expected) <= 0.001]
        if len(matches) != 1:
            raise ValueError('Projected source edge endpoint missing or ambiguous: '+str(len(matches)))
        anchors.append(matches[0])
    if anchors[0] is anchors[1]:
        raise ValueError('Boundary anchors must be distinct projected points')
    return anchors


def create_middle_boundary(doc, specification):
    """投影A面两条源边，按端点间距约束建立切除边界，保留原始面依赖。"""
    part = doc.Part
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    if 'source_face_pairs' in specification:
        raise ValueError('legacy face IDs are unsupported')
    references = _bind_surface_edges(doc, resolve_object(part, specification['surface_path']), specification['source_edge_bindings'])
    sketch = _create_positioned_sketch(doc, support, '中间段边界草绘图', specification)
    drawing = sketch.OpenEdition()
    try:
        for reference in references:
            drawing.CreateProjection(reference).Construction = True
        anchors = _projected_edge_anchors(sketch, specification)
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
            offset = constraints.AddBiEltCst(1, ref(lines[index]), ref(vertical))
            offset.Name = '偏移.462' if index == 1 else '偏移.464'
            offset.Dimension.Value = value
        for point, line in zip(anchors, [lines[0], lines[2]]):
            constraints.AddBiEltCst(1, ref(point), ref(line)).Dimension.Value = specification['edge_clearance_mm']
        for index, key in [(0, '偏移.458'), (2, '偏移.460')]:
            measurement = constraints.AddBiEltCst(1, ref(lines[index]), ref(horizontal))
            measurement.Name = key
            measurement.Mode = 1
    finally:
        sketch.CloseEdition()
    part.Update()
    return sketch


def create_middle_cut(doc, sketch, spans):
    part = doc.Part
    body = part.Bodies.Item('辐条中间段')
    # 原件保留闭合轮廓内侧；普通Pocket保留相反侧，改用可编辑保留域求交。
    depth = spoke_extent.span(doc, part.Bodies.Item('辐条中间段'), spoke_extent.normal(sketch), 'middle_retention', spans)
    retained = part.Bodies.Add()
    retained.Name = '中间段保留域'
    part.InWorkObject = retained
    pad = part.ShapeFactory.AddNewPad(sketch, depth)
    pad.Name = '中间段边界保留域'
    pad.DirectionOrientation = 0
    part.Update()
    part.InWorkObject = body
    intersection = part.ShapeFactory.AddNewIntersect(retained)
    intersection.Name = '中间段边界保留'
    part.Update()
    return body


def create_middle_draft(doc, specification, spans):
    """复现中间段中性拉伸面，以两个标准Draft实现原件双侧拔模。"""
    import re
    import pythoncom
    import win32com.client
    part = doc.Part
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    body = part.Bodies.Item('辐条中间段')
    selection = doc.Selection
    selection.Clear()
    definition = specification['draft']
    axis = resolve_object(part, specification['support_binding']['axis_path'])
    direction_support = resolve_object(part, definition['extrude_direction_path'])
    direction_ref = part.CreateReferenceFromObject(direction_support)
    pulling = [-v for v in unit(_values(axis, 'GetZAxis', 3))]
    direction = part.HybridShapeFactory.AddNewDirection(direction_ref)
    profile = support.HybridSketches.Item('中间段草绘图')
    extent = spoke_extent.support_span(doc, body, profile, direction, 'middle_neutral', spans)
    plane = part.HybridShapeFactory.AddNewExtrude(
        part.CreateReferenceFromObject(support.HybridSketches.Item('中间段草绘图')),
        extent, extent, direction)
    plane.Name = '辐条中间段中性面'
    support.AppendHybridShape(plane)
    part.UpdateObject(plane)
    neutral = part.CreateReferenceFromObject(plane)
    # 从实际中性面取平面轴系；按其法向半空间选择第一侧之后剩余的两张面。
    measurable = doc.GetWorkbench('SPAWorkbench').GetMeasurable(neutral)
    coordinates = win32com.client.VARIANT(
        pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0] * 9)
    measurable._oleobj_.Invoke(measurable._oleobj_.GetIDsOfNames('GetPlane'), 0, 1, 0, coordinates)
    origin, u, v = coordinates.value[:3], coordinates.value[3:6], coordinates.value[6:9]
    normal = [u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]]
    if sum(normal[i] * pulling[i] for i in range(3)) > 0:
        normal = [-value for value in normal]
    empty = part.CreateReferenceFromName('')
    for side in range(2):
        selection.Add(body)
        selection.Search('Topology.CGMFace,sel')
        faces = [selection.Item2(i).Reference for i in range(1, selection.Count2 + 1)]
        selection.Clear()
        candidates = []
        for face in faces:
            if not re.search(r'Face:\(Brp:\(Pad\.\d+;0:\(Brp:\(Sketch\.\d+;[24]\)\)', face.DisplayName):
                continue
            if side:
                center = win32com.client.VARIANT(
                    pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0] * 3)
                measured = doc.GetWorkbench('SPAWorkbench').GetMeasurable(face)
                measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames('GetCOG'), 0, 1, 0, center)
                if sum((center.value[i] - origin[i]) * normal[i] for i in range(3)) <= 0:
                    continue
            candidates.append(face)
        if len(candidates) != 2:
            raise ValueError(f'Expected two middle boundary faces for draft side {side + 1}')
        part.InWorkObject = body
        draft = part.ShapeFactory.AddNewDraft(
            candidates[0], empty, 0, empty,
            *[value * (-1 if side else 1) for value in pulling],
            0, definition['angle_deg'], 0)
        domain = draft.DraftDomains.Item(1)
        domain.AddFaceToDraft(candidates[1])
        domain.NeutralElement = neutral
        draft.PartingElement = neutral
        draft.Name = '辐条中间段拔模' + ('第二侧' if side else '')
        part.Update()
    return body
