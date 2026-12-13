"""轮圈截面、扫掠和连接的原生CAD操作；工序顺序由流程负责。"""
import math
from .datum import vector, dot, unit
from . import cad_frame
from .baffle import validate_profile


def rectangle(doc,body,name,frame,width,thickness):
    """中心矩形截面及明确的起始顶点，厚度两侧各占一半。"""
    for value in (width,thickness):
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<=0:
            raise ValueError('Section dimensions must be positive finite millimetres')
    points=[[-width/2,-thickness/2],[width/2,-thickness/2],
            [width/2,thickness/2],[-width/2,thickness/2]]
    validate_profile(points,frame,thickness)
    part=doc.Part
    origin,x,y=frame[:3],frame[3:6],frame[6:9]
    normal=[x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]]
    support=part.HybridBodies.Add();support.Name=name+'_Support'
    factory=part.HybridShapeFactory
    plane=factory.AddNewPlaneEquation(*normal,dot(origin,normal))
    support.AppendHybridShape(plane)
    corners=[]
    for index,point in enumerate(points):
        corner=factory.AddNewPointCoord(*[origin[i]+point[0]*x[i]+point[1]*y[i] for i in range(3)])
        corner.Name=name+'_Corner_'+str(index);support.AppendHybridShape(corner);corners.append(corner)
    part.Update();part.InWorkObject=body
    sketch=body.Sketches.Add(part.CreateReferenceFromObject(plane));sketch.Name=name
    cad_frame.set_verified(sketch,frame)
    drawing=sketch.OpenEdition()
    try:
        vertices=[drawing.CreatePoint(*point) for point in points]
        for i,a in enumerate(points):
            edge=drawing.CreateLine(*a,*points[(i+1)%4])
            edge.StartPoint=vertices[i];edge.EndPoint=vertices[(i+1)%4]
    finally:sketch.CloseEdition()
    part.Update()
    return sketch,corners


def circle(doc, body, name, frame, radius):
    if isinstance(radius,bool) or not isinstance(radius,(int,float)) or not math.isfinite(radius) or radius<=0:
        raise ValueError('Radius must be positive finite millimetres')
    if len(frame)!=9:
        raise ValueError('Section frame requires nine coordinates')
    origin=vector(frame[:3]); x=vector(frame[3:6]); y=vector(frame[6:])
    if abs(dot(x,x)-1)>1e-8 or abs(dot(y,y)-1)>1e-8 or abs(dot(x,y))>1e-8:
        raise ValueError('Section frame must be orthonormal')
    part=doc.Part
    normal=[x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]]
    support=part.HybridBodies.Add();support.Name=name+'_Support'
    plane=part.HybridShapeFactory.AddNewPlaneEquation(*normal,dot(origin,normal))
    support.AppendHybridShape(plane)
    part.Update()
    part.InWorkObject=body
    sketch=body.Sketches.Add(part.CreateReferenceFromObject(plane))
    sketch.Name=name
    cad_frame.set_verified(sketch,frame)
    factory=sketch.OpenEdition()
    try:
        factory.CreateClosedCircle(0,0,radius)
    finally:
        sketch.CloseEdition()
    part.Update()
    return sketch


class RibUpdateError(RuntimeError):
    """更新返回 E_FAIL 且该 Rib 未更新，尚不能断定是路径或截面问题。"""


def sweep(doc, body, profile, guide, name):
    part=doc.Part
    part.InWorkObject=body
    feature=part.ShapeFactory.AddNewRibFromRef(part.CreateReferenceFromObject(profile),part.CreateReferenceFromObject(guide))
    feature.Name=name
    feature.SetKeepAngleOption()
    feature.MoveProfileToPath=False
    try:
        part.Update()
    except Exception as error:
        info = getattr(error, 'excepinfo', None)
        if (getattr(error, 'hresult', None) == -2147352567
                and isinstance(info, tuple) and len(info) == 6 and info[5] == -2147467259):
            try:
                stale = part.IsUpToDate(feature) is False
            except Exception:
                stale = False
            if stale:
                raise RibUpdateError(f'{name} 未更新。{error}') from error
        raise
    return feature


def bridge(doc, body, profiles, closing_points, name, guides=(), tangent_supports=()):
    """按明确的截面顺序连接；调用者保证端部匹配，保留可编辑Loft。"""
    if len(profiles)<2 or len(profiles)!=len(closing_points):
        raise ValueError('Bridge requires paired sections and closing points')
    if tangent_supports and len(tangent_supports)!=2:
        raise ValueError('Loft requires both start and end tangent supports')
    part=doc.Part
    part.InWorkObject=body
    feature=part.ShapeFactory.AddNewLoft()
    feature.Name=name
    for profile,point in zip(profiles,closing_points):
        feature.HybridShape.AddSectionToLoft(part.CreateReferenceFromObject(profile),1,part.CreateReferenceFromObject(point))
    for guide in guides:
        feature.HybridShape.AddGuide(part.CreateReferenceFromObject(guide))
    if tangent_supports:
        feature.HybridShape.SetStartSectionTangent(part.CreateReferenceFromObject(tangent_supports[0]))
        feature.HybridShape.SetEndSectionTangent(part.CreateReferenceFromObject(tangent_supports[1]))
    part.Update()
    return feature


def _guide_end_frames(doc,reference,support):
    """读取沿引导线前进的端部法平面，不推断截面绕轴转角。"""
    import pythoncom,win32com.client
    part=doc.Part;factory=part.HybridShapeFactory;spa=doc.GetWorkbench('SPAWorkbench');result={}
    # 过近的样条百分比点可能被内核吸附到端点；短弦只定正负，不作为法向或DS容差。
    for label,fraction,near_fraction in [('start',0.0,.001),('end',1.0,.999)]:
        coordinates=[];points=[]
        for index,value in enumerate([fraction,near_fraction]):
            point=factory.AddNewPointOnCurveFromPercent(reference,value,False)
            point.Name='B45_'+label+'_Point_'+str(index);support.AppendHybridShape(point);part.UpdateObject(point)
            measured=spa.GetMeasurable(part.CreateReferenceFromObject(point))
            values=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*3)
            measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames('GetPoint'),0,1,0,values)
            coordinates.append(list(values.value));points.append(point)
        plane=factory.AddNewPlaneNormal(reference,part.CreateReferenceFromObject(points[0]))
        plane.Name='B45_'+label+'_Plane';support.AppendHybridShape(plane);part.UpdateObject(plane)
        measured=spa.GetMeasurable(part.CreateReferenceFromObject(plane))
        values=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*9)
        measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames('GetPlane'),0,1,0,values)
        x,y=list(values.value[3:6]),list(values.value[6:9])
        normal=[x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]]
        travel=unit([b-a for a,b in zip(coordinates[0],coordinates[1])])
        if label=='end':travel=[-v for v in travel]
        alignment=dot(normal,travel)
        if abs(alignment)<1e-8:raise ValueError('Endpoint plane cannot determine guide orientation')
        if alignment<0:x=[-v for v in x]
        result[label]={'center_mm':coordinates[0],'x':x,'y':y}
    return result


def circle_end_sections(doc,reference,support,radius):
    result={label:{**frame,'radius_mm':radius} for label,frame in _guide_end_frames(doc,reference,support).items()}
    _verify_circle_end_faces(doc,result)
    return {'coordinate_system':'design_global','section_kind':'circle','sections':result}


def _verify_circle_end_faces(doc,end_sections):
    """将引导线推导的圆截面与实际Rib端面核对；容差仅用于几何身份一致性。"""
    import pythoncom,win32com.client
    selection=doc.Selection;selection.Clear();selection.Add(doc.Part.MainBody)
    try:
        selection.Search('Topology.CGMFace,sel')
        references=[selection.Item2(i).Reference for i in range(1,selection.Count2+1)]
    finally:selection.Clear()
    spa=doc.GetWorkbench('SPAWorkbench');faces=[]
    for reference in references:
        measured=spa.GetMeasurable(reference)
        # 本机SPA实际平面端面的GeometryName为7；不将侧面近似成端面。
        if measured.GeometryName!=7:continue
        center=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*3)
        plane=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*9)
        for method,value in [('GetCOG',center),('GetPlane',plane)]:
            measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames(method),0,1,0,value)
        x,y=list(plane.value[3:6]),list(plane.value[6:9])
        normal=unit([x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]])
        faces.append((list(center.value),normal,measured.Area*1e6))
    matched=[]
    for label,spec in end_sections.items():
        x,y=spec['x'],spec['y']
        normal=unit([x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]])
        expected_area=math.pi*spec['radius_mm']**2
        candidates=[i for i,(center,axis,area) in enumerate(faces)
                    if math.dist(center,spec['center_mm'])<=1e-6
                    and abs(abs(dot(normal,axis))-1)<=1e-8 and abs(area-expected_area)<=1e-6]
        if len(candidates)!=1 or candidates[0] in matched:
            raise ValueError('Sweep endpoint does not match one distinct planar circular cap: '+label)
        matched.append(candidates[0])


def rectangle_end_sections(doc,reference,support,width,thickness,start_direction,end_direction):
    """从实际矩形端面读回方向；显式参照只消除轴正负/正方形歧义，不改造实体。"""
    import pythoncom,win32com.client
    frames=_guide_end_frames(doc,reference,support)
    hints={'start':unit(start_direction),'end':unit(end_direction)}
    spa=doc.GetWorkbench('SPAWorkbench');selection=doc.Selection;references={}
    try:
        for kind in ('CGMFace','CGMEdge'):
            selection.Clear();selection.Add(doc.Part.MainBody);selection.Search('Topology.'+kind+',sel')
            references[kind]=[selection.Item2(i).Reference for i in range(1,selection.Count2+1)]
    finally:selection.Clear()
    def read(measured,method,count):
        values=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*count)
        measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames(method),0,1,0,values)
        return list(values.value)
    edges=[]
    for ref in references['CGMEdge']:
        measured=spa.GetMeasurable(ref)
        if measured.GeometryName!=10:continue
        points=read(measured,'GetPointsOnCurve',9);ends=[points[:3],points[6:]]
        if abs(math.dist(*ends)-measured.Length)>1e-6:raise ValueError('Endpoint edge is not a straight segment')
        if not any(min(max(math.dist(a,b) for a,b in zip(ends,order)) for order in [other,other[::-1]])<=1e-6 for other in edges):edges.append(ends)
    faces=[]
    for ref in references['CGMFace']:
        measured=spa.GetMeasurable(ref)
        if measured.GeometryName==7 and abs(measured.Area*1e6-width*thickness)<=1e-6:
            faces.append(read(measured,'GetCOG',3))
    result={};matched=[]
    for label,frame in frames.items():
        center=frame['center_mm'];x,y=frame['x'],frame['y']
        normal=unit([x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]])
        candidates=[i for i,c in enumerate(faces) if math.dist(c,center)<=1e-6]
        if len(candidates)!=1 or candidates[0] in matched:raise ValueError('Rectangle endpoint requires one distinct planar cap: '+label)
        matched.append(candidates[0])
        boundary=[edge for edge in edges if all(abs(dot([a-b for a,b in zip(point,center)],normal))<=1e-6 for point in edge)]
        if len(boundary)!=4:raise ValueError('Rectangle endpoint requires four distinct straight edges: '+label)
        axes=[];corners=[]
        for edge in boundary:
            for point in edge:
                if not any(math.dist(point,c)<=1e-6 for c in corners):corners.append(point)
            if abs(math.dist(*edge)-thickness)<=1e-6:
                axis=unit([b-a for a,b in zip(*edge)])
                if not any(abs(dot(axis,a))>1-1e-8 for a in axes):axes.append(axis)
        ranked=sorted([(abs(dot(axis,hints[label])),axis) for axis in axes],key=lambda item:item[0],reverse=True)
        if not ranked or ranked[0][0]<1e-8 or (len(ranked)>1 and ranked[0][0]-ranked[1][0]<1e-8):
            raise ValueError('Thickness direction does not uniquely orient actual endpoint: '+label)
        y=ranked[0][1]
        if dot(y,hints[label])<0:y=[-v for v in y]
        x=[y[1]*normal[2]-y[2]*normal[1],y[2]*normal[0]-y[0]*normal[2],y[0]*normal[1]-y[1]*normal[0]]
        predicted=[[center[i]+sx*width/2*x[i]+sy*thickness/2*y[i] for i in range(3)] for sx,sy in [(-1,-1),(1,-1),(1,1),(-1,1)]]
        if len(corners)!=4 or max(min(math.dist(point,c) for c in corners) for point in predicted)>1e-6:
            raise ValueError('Measured endpoint is not the declared rectangle: '+label)
        result[label]={'center_mm':center,'x':x,'y':y,'width_mm':width,'thickness_mm':thickness}
    return {'coordinate_system':'design_global','section_kind':'rectangle','sections':result}
