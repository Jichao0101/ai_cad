"""真实step4桥接：将源约束绑定到重建定位体，保留原生样条依赖。"""
import math


def create_splines(doc, specification):
    """源坐标仅用于定位拓扑对象，样条实际引用顶点和切向支撑边。"""
    import pythoncom
    import win32com.client
    part = doc.Part
    spa = doc.GetWorkbench('SPAWorkbench')
    selection = doc.Selection
    topology = {}
    for body_name in {point['body'] for spline in specification['splines'] for point in spline['points']}:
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
    support = part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
    group = support.HybridBodies.Add()
    group.Name = specification['name']
    part.InWorkObject = group
    for definition in specification['splines']:
        spline = part.HybridShapeFactory.AddNewSpline()
        spline.SetSplineType(definition['spline_type'])
        spline.SetClosing(definition['closed'])
        for point in definition['points']:
            records = topology[point['body']]
            ranked = sorted(records['CGMVertex'], key=lambda item: math.dist(item[1], point['position_mm']))
            vertex, position = ranked[0]
            # 1微米为本样件拓扑重绑护栏，不是设计/DS容差。
            if math.dist(position, point['position_mm']) > 0.001:
                raise ValueError(f"Source bridge vertex not found: {definition['name']}")
            if len(ranked) > 1 and math.dist(ranked[1][1], point['position_mm']) < 0.001:
                raise ValueError(f"Ambiguous source bridge vertex: {definition['name']}")
            source_samples = point['curve_samples_mm']
            source_direction = [source_samples[i+6]-source_samples[i] for i in range(3)]
            candidates = []
            for reference, samples in records['CGMEdge']:
                if min(math.dist(position, samples[:3]), math.dist(position, samples[6:])) > 1e-6:
                    continue
                direction = [samples[i+6]-samples[i] for i in range(3)]
                cosine = sum(direction[i]*source_direction[i] for i in range(3)) / (
                    math.sqrt(sum(value*value for value in direction)) *
                    math.sqrt(sum(value*value for value in source_direction)))
                candidates.append((abs(cosine), cosine, reference))
            candidates.sort(key=lambda item: item[0], reverse=True)
            if not candidates or candidates[0][0] < 0.8 or (
                    len(candidates) > 1 and candidates[0][0]-candidates[1][0] < 0.1):
                raise ValueError(f"Ambiguous bridge tangent edge: {definition['name']}")
            edge = candidates[0][2]
            extracted = part.HybridShapeFactory.AddNewExtract(edge)
            extracted.PropagationType = 1
            extracted.Name = definition['name'] + '切向支撑'
            group.AppendHybridShape(extracted)
            part.UpdateObject(extracted)
            anchored = part.HybridShapeFactory.AddNewPointCoord(0., 0., 0.)
            anchored.PtRef = vertex
            anchored.Name = definition['name'] + '关联端点'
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
            inversion = 1 if sum(values.value[i]*point['spline_tangent'][i] for i in range(3)) > 0 else -1
            spline.AddPointWithConstraintFromCurve(
                part.CreateReferenceFromObject(anchored), part.CreateReferenceFromObject(extracted),
                point['tension'], inversion, point['continuity'])
        spline.Name = definition['name']
        group.AppendHybridShape(spline)
        part.UpdateObject(spline)
    return group
