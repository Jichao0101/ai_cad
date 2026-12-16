"""真实step4桥接：将源约束绑定到重建定位体，保留原生样条依赖。"""
import math
import heapq
import re


# 0090、0098 共用该样件的拼接精度。禁止为通过封闭检查自动放宽。
JOIN_MM = .001


def verify_join(join):
    actual = float(join.GetDeviation())
    if not math.isclose(actual,JOIN_MM,rel_tol=0,abs_tol=1e-9) or not join.GetConnex():
        raise ValueError('桥接合并精度或连通设置不一致')
    return actual


def read_joins(doc, groups):
    support = doc.Part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    result = {}
    for spec in groups:
        name = spec['name']
        group = support.HybridBodies.Item(name)
        join = group.HybridShapes.Item(name+'封闭面')
        if not doc.Part.IsUpToDate(join):
            raise ValueError(name+'封闭面未更新')
        result[name] = verify_join(join)
    return result


def _boundary_topology(doc, body_name):
    """读取定位体实际端边及邻接面，避免源BRep的未修剪底层曲线误导边界。"""
    import pythoncom
    import win32com.client
    selection = doc.Selection
    body = doc.Part.Bodies.Item(body_name)
    spa = doc.GetWorkbench('SPAWorkbench')
    selection.Clear()
    selection.Add(body)
    selection.Search('Topology.CGMFace,sel')
    faces = []
    for i in range(1, selection.Count2 + 1):
        reference = selection.Item2(i).Reference
        name = reference.DisplayName
        faces.append(reference)
    selection.Clear()
    selection.Add(body)
    selection.Search('Topology.CGMEdge,sel')
    vertices, edges = [], []
    for i in range(1, selection.Count2 + 1):
        reference = selection.Item2(i).Reference
        measured = spa.GetMeasurable(reference)
        values = win32com.client.VARIANT(
            pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.] * 9)
        measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames('GetPointsOnCurve'), 0, 1, 0, values)
        endpoints = []
        for position in (list(values.value[:3]), list(values.value[6:])):
            matches = [j for j, vertex in enumerate(vertices) if math.dist(vertex, position) < 1e-6]
            if not matches:
                vertices.append(position)
            endpoints.append(matches[0] if matches else len(vertices)-1)
        # 精确截取Face括号块；后面的ResultOUT不属于拓扑身份。
        adjacent = []
        for face in faces:
            name = face.DisplayName
            start = name.index('Face:')
            level, end = 0, start
            for end in range(start + 5, len(name)):
                level += (name[end] == '(') - (name[end] == ')')
                if level == 0:
                    break
            if name[start:end+1] in reference.DisplayName:
                adjacent.append(face)
        edges.append((reference, endpoints, measured.Length, adjacent))
    selection.Clear()
    return vertices, edges


def _end_boundary(topology, positions):
    """在两个源样条端点之间找定位体端部的最短原生边链。"""
    vertices, edges = topology
    anchors = []
    for position in positions:
        index = min(range(len(vertices)), key=lambda i: math.dist(vertices[i], position))
        if math.dist(vertices[index], position) > .001:
            raise ValueError('Fill endpoint cannot bind to reconstructed locator')
        anchors.append(index)
    queue = [(0., anchors[0], [])]
    visited = set()
    while queue:
        distance, vertex, path = heapq.heappop(queue)
        if vertex in visited:
            continue
        if vertex == anchors[1]:
            return [edges[i] for i in path]
        visited.add(vertex)
        for i, (_, endpoints, length, _) in enumerate(edges):
            if vertex in endpoints:
                other = endpoints[1] if endpoints[0] == vertex else endpoints[0]
                heapq.heappush(queue, (distance + length, other, path + [i]))
    raise ValueError('Locator end boundary is disconnected')


def _current_endpoints(doc, group, specification):
    """下游边链及封口消费本次样条关联点，当前文档是几何位置的唯一来源。"""
    from .native_datum import _values
    result = {}
    spa = doc.GetWorkbench('SPAWorkbench')
    for spline in specification['splines']:
        for index, point in enumerate(spline['points'], 1):
            key = (spline['name'], point['body'])
            if key in result:
                raise ValueError('Bridge endpoints must bind distinct locator bodies')
            anchor = group.HybridShapes.Item(spline['name'] + '关联端点' + str(index))
            if not doc.Part.IsUpToDate(anchor):
                raise ValueError('Bridge endpoint is not up to date: '+anchor.Name)
            measured = spa.GetMeasurable(doc.Part.CreateReferenceFromObject(anchor))
            result[key] = _values(measured, 'GetPoint', 3)
    return result


def create_fills(doc, specification):
    """按原件闭环边和切向支撑生成六张桥接面，不复制原件结果面。"""
    part = doc.Part
    factory = part.HybridShapeFactory
    group = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建').HybridBodies.Item(specification['name'])
    part.InWorkObject = group
    endpoints = _current_endpoints(doc, group, specification)
    topology = {name: _boundary_topology(doc, name) for name in
                {b['body'] for f in specification['fills'] for b in f['bounds'] if 'body' in b}}
    result = []
    for definition in specification['fills']:
        fill = factory.AddNewFill()
        fill.Continuity = definition['continuity']
        fill.AdvancedTolerantMode = definition['tolerant_mode']
        curve_names = [b['spline'] for b in definition['bounds'] if 'spline' in b]
        completed = set()
        for bound in definition['bounds']:
            if 'spline' in bound:
                fill.AddBound(part.CreateReferenceFromObject(group.HybridShapes.Item(bound['spline'])))
                continue
            body_name = bound['body']
            if body_name in completed:
                continue
            completed.add(body_name)
            positions = [endpoints[(name, body_name)] for name in curve_names]
            # 多条连续体边必须按闭环顺序排列，末端接随后列出的第一条样条。
            path = _end_boundary(topology[body_name], positions[::-1])
            expected = sum(b.get('body') == body_name for b in definition['bounds'])
            if len(path) != expected:
                raise ValueError(f"{definition['name']}: expected {expected} native bounds, got {len(path)}")
            for reference, _, _, adjacent in path:
                extracted = factory.AddNewExtract(reference)
                extracted.PropagationType = 1
                group.AppendHybridShape(extracted)
                part.UpdateObject(extracted)
                boundary = part.CreateReferenceFromObject(extracted)
                fill.AddBound(boundary)
                if bound['support']:
                    if body_name == '辐条轮圈段':
                        candidates = [f for f in adjacent if 'Brp:(Rib.' in f.DisplayName]
                    else:
                        candidates = [f for f in adjacent if not re.search(r'Brp:\(Pad\.\d+;5:', f.DisplayName)]
                    if len(candidates) != 1:
                        raise ValueError(f"{definition['name']}: ambiguous tangent support ({len(candidates)})")
                    surface = factory.AddNewExtract(candidates[0])
                    # 原件ExtractMulti使用切向传播；局部单面会改变Fill求解的支撑域。
                    surface.PropagationType = 2
                    group.AppendHybridShape(surface)
                    part.UpdateObject(surface)
                    fill.AddSupportAtBound(boundary, part.CreateReferenceFromObject(surface))
        fill.Name = definition['name']
        group.AppendHybridShape(fill)
        part.UpdateObject(fill)
        result.append(fill)
    return result


def close_bridge(doc, specification):
    """六张Fill加定位体端面形成闭合壳，再以原生CloseSurface实体化。"""
    part = doc.Part
    factory = part.HybridShapeFactory
    group = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建').HybridBodies.Item(specification['name'])
    endpoints = _current_endpoints(doc, group, specification)
    part.InWorkObject = group
    caps = []
    for endpoint in range(2):
        points = [s['points'][endpoint] for s in specification['splines']]
        body_name = points[0]['body']
        positions = [endpoints[(s['name'], body_name)] for s in specification['splines']]
        topology = _boundary_topology(doc, body_name)
        if body_name == '辐条轮圈段':
            # 原件内侧面从两侧Rib面起始，以切向传播得到封口面。
            faces = []
            for indices in [(0, 1), (1, 2)]:
                edge = _end_boundary(topology, [positions[i] for i in indices])[0]
                candidates = [f for f in edge[3] if 'Brp:(Rib.' in f.DisplayName]
                if len(candidates) != 1:
                    raise ValueError('Ambiguous rim closing surface')
                faces.append(candidates[0])
            extracted_faces = []
            for face in faces:
                extracted = factory.AddNewExtract(face)
                extracted.PropagationType = 2
                group.AppendHybridShape(extracted)
                part.UpdateObject(extracted)
                extracted_faces.append(part.CreateReferenceFromObject(extracted))
            # 当前V5拒绝多重提取的约束添加，用两个原生提取再Join保留关联。
            cap = factory.AddNewJoin(*extracted_faces)
            cap.SetDeviation(JOIN_MM)
            cap.SetConnex(True)
        else:
            common = None
            references = {}
            for i in range(len(points)):
                path = _end_boundary(topology, [positions[i], positions[(i+1) % len(points)]])
                for edge in path:
                    current = {f.DisplayName: f for f in edge[3]}
                    references.update(current)
                    common = set(current) if common is None else common.intersection(current)
            if len(common) != 1:
                raise ValueError(f'{body_name}: closing face cannot be uniquely identified')
            cap = factory.AddNewExtract(references[next(iter(common))])
            cap.PropagationType = 2
        cap.Name = specification['join']['elements'][6+endpoint]
        group.AppendHybridShape(cap)
        part.UpdateObject(cap)
        caps.append(cap)
    surfaces = [group.HybridShapes.Item(f['name']) for f in specification['fills']] + caps
    join = factory.AddNewJoin(part.CreateReferenceFromObject(surfaces[0]), part.CreateReferenceFromObject(surfaces[1]))
    for surface in surfaces[2:]:
        join.AddElement(part.CreateReferenceFromObject(surface))
    join.SetDeviation(JOIN_MM)
    for setting, value in specification['join'].items():
        if setting != 'elements':
            getattr(join, 'Set'+setting)(value)
    join.Name = specification['name'] + '封闭面'
    group.AppendHybridShape(join)
    part.UpdateObject(join)
    verify_join(join)
    body = part.Bodies.Add()
    body.Name = specification['name'].replace('桥接段', '桥接封闭段')
    part.InWorkObject = body
    solid = part.ShapeFactory.AddNewCloseSurface(part.CreateReferenceFromObject(join))
    part.UpdateObject(solid)
    return body


def _vertex_construction(name):
    """从本定位体原生邻接关系读取构造槽和草图元素，忽略宿主自动编号。"""
    return {
        'pad_slots': [list(pair) for pair in sorted({(int(slot), int(report)) for slot, report in
            re.findall(r'Brp:\(Pad\.\d+;(\d+):\(Brp:\(Sketch\.\d+;(\d+)\)\)', name)})],
        'rib_profile_reports': sorted({int(report) for report in
            re.findall(r';Brp:\(Sketch\.\d+;(\d+)\)\)', name)})}


def _select_vertex(vertices, construction):
    """已有构造关系需唯一满足；不用距离猜测缺失或分裂后的连接点。"""
    if (not isinstance(construction, dict) or set(construction) != {'pad_slots','rib_profile_reports'}
            or not construction['pad_slots']):
        raise ValueError('Bridge vertex requires an explicit construction selector')
    matches = [(ref, position) for ref, position in vertices
               if _vertex_construction(ref.DisplayName) == construction]
    if len(matches) != 1:
        raise ValueError('Bridge construction vertex missing or ambiguous: '+str(len(matches)))
    return matches[0]


def _select_tangent(edges, position, construction, sense):
    """在当前端点邻接边中唯一匹配构造关系，方向相对于支撑边内部而非世界坐标。"""
    if sense not in (-1, 1) or isinstance(sense, bool):
        raise ValueError('Bridge tangent sense must be -1 or 1')
    matches = []
    for reference, samples in edges:
        endpoints = [math.dist(position, samples[:3]) < 1e-6,
                     math.dist(position, samples[6:]) < 1e-6]
        if sum(endpoints) != 1 or _vertex_construction(reference.DisplayName) != construction:
            continue
        interior = [sense * (samples[i+3] - position[i]) for i in range(3)]
        if not all(math.isfinite(v) for v in interior) or math.sqrt(sum(v*v for v in interior)) < 1e-9:
            raise ValueError('Degenerate bridge tangent support')
        matches.append((reference, interior))
    if len(matches) != 1:
        raise ValueError('Bridge construction tangent missing or ambiguous: '+str(len(matches)))
    return matches[0]


def _spline_topology(doc,names):
    import pythoncom
    import win32com.client
    part = doc.Part
    spa = doc.GetWorkbench('SPAWorkbench')
    selection = doc.Selection
    topology = {}
    for body_name in names:
        body = part.Bodies.Item(body_name)
        records = {}
        for kind, method, size in [('CGMVertex', 'GetPoint', 3), ('CGMEdge', 'GetPointsOnCurve', 9)]:
            selection.Clear()
            selection.Add(body)
            selection.Search(f'Topology.{kind},sel')
            items = []
            for i in range(1, selection.Count2 + 1):
                reference = selection.Item2(i).Reference
                measured = spa.GetMeasurable(reference)
                values = win32com.client.VARIANT(
                    pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.] * size)
                measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames(method), 0, 1, 0, values)
                items.append((reference, list(values.value)))
            records[kind] = items
        topology[body_name] = records
    selection.Clear()
    return topology


def verify_middle_supports(doc, points):
    if not points:
        raise ValueError('中间段缺少桥接引用')
    records=_spline_topology(doc, ['辐条中间段'])['辐条中间段']
    for point in points:
        _, position = _select_vertex(records['CGMVertex'], point['vertex_construction'])
        _select_tangent(records['CGMEdge'], position, point['tangent_construction'],
                        point['tangent_interior_sense'])


def create_splines(doc, specification):
    """按当前定位体构造关系选择顶点，样条关联实际顶点和切向支撑边。"""
    import pythoncom
    import win32com.client
    part = doc.Part
    names={point['body'] for spline in specification['splines'] for point in spline['points']}
    topology=_spline_topology(doc,names)
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    group = support.HybridBodies.Add()
    group.Name = specification['name']
    part.InWorkObject = group
    for definition in specification['splines']:
        spline = part.HybridShapeFactory.AddNewSpline()
        spline.SetSplineType(definition['spline_type'])
        spline.SetClosing(definition['closed'])
        for endpoint_index, point in enumerate(definition['points'], 1):
            records = topology[point['body']]
            vertex, position = _select_vertex(records['CGMVertex'], point['vertex_construction'])
            edge, expected_direction = _select_tangent(records['CGMEdge'], position,
                point['tangent_construction'], point['tangent_interior_sense'])
            extracted = part.HybridShapeFactory.AddNewExtract(edge)
            extracted.PropagationType = 1
            extracted.Name = definition['name'] + '切向支撑'
            group.AppendHybridShape(extracted)
            part.UpdateObject(extracted)
            anchored = part.HybridShapeFactory.AddNewPointCoord(0., 0., 0.)
            anchored.PtRef = vertex
            anchored.Name = definition['name'] + '关联端点' + str(endpoint_index)
            group.AppendHybridShape(anchored)
            part.UpdateObject(anchored)
            tangent = part.HybridShapeFactory.AddNewLineTangency(
                part.CreateReferenceFromObject(extracted), part.CreateReferenceFromObject(anchored), 0., 1., False)
            tangent.Name = definition['name'] + '切向方向'
            group.AppendHybridShape(tangent)
            part.UpdateObject(tangent)
            values = win32com.client.VARIANT(
                pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.] * 3)
            tangent._oleobj_.Invoke(tangent._oleobj_.GetIDsOfNames('GetDirection'), 0, 1, 0, values)
            alignment = sum(values.value[i]*expected_direction[i] for i in range(3))
            if not math.isfinite(alignment) or abs(alignment) < 1e-9:
                raise ValueError('Bridge tangent orientation is indeterminate')
            inversion = 1 if alignment > 0 else -1
            spline.AddPointWithConstraintFromCurve(
                part.CreateReferenceFromObject(anchored), part.CreateReferenceFromObject(extracted),
                point['tension'], inversion, point['continuity'])
        spline.Name = definition['name']
        group.AppendHybridShape(spline)
        part.UpdateObject(spline)
    return group
