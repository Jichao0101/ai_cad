"""由具名原生边界填充、合并并封闭辐条连接体；不拟合或猜测边界。"""
import math
from .inputs import resolve_object
from . import sections
from .datum import vector, dot


def create_demo(doc, basis, parameters):
    """仅用于已授权的能力演示：三个显式截面和中点偏移生成样条边界，再走真实曲面工序。"""
    specifications = parameters['sections']
    offsets = parameters['curve_offsets_mm']
    if len(specifications) != 3 or len(offsets) != 2:
        raise ValueError('Surface demo needs three sections and two explicit curve offsets')
    tension = parameters['tangent_tension']
    if isinstance(tension, bool) or not isinstance(tension, (int, float)) or not math.isfinite(tension) or tension <= 0:
        raise ValueError('Demo tangent tension must be explicit and positive')
    part = doc.Part; factory = part.HybridShapeFactory
    support = part.HybridBodies.Add(); support.Name = 'B60_DemoBoundaries'
    def rotate(value):
        return [sum(value[j]*basis[key][i] for j,key in enumerate(('x','y','z'))) for i in range(3)]
    def path(item):
        return [{'collection':'HybridBodies','name':support.Name}, {'collection':'HybridShapes','name':item.Name}]
    corners=[];perimeters=[];normals=[]
    for index,spec in enumerate(specifications):
        origin=[a+b for a,b in zip(basis['origin_mm'],rotate(vector(spec['center_mm'])))]
        x=rotate(vector(spec['x']));y=rotate(vector(spec['y']))
        normals.append([x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]])
        _,points=sections.rectangle(doc,part.MainBody,'B60_DemoSection_'+str(index),
                                    origin+x+y,spec['width_mm'],parameters['thickness_mm'])
        corners.append(points);edges=[]
        for k in range(4):
            line=factory.AddNewLinePtPt(part.CreateReferenceFromObject(points[k]),part.CreateReferenceFromObject(points[(k+1)%4]))
            line.Name='B60_DemoEdge_'+str(index)+'_'+str(k);support.AppendHybridShape(line);edges.append(path(line))
        perimeters.append(edges)
    connections={};guide_length=0.0
    for index in range(2):
        guides=[]
        chord=rotate([b-a for a,b in zip(specifications[index]['center_mm'],specifications[index+1]['center_mm'])])
        for k,(start,end) in enumerate(zip(corners[index],corners[index+1])):
            start_ref=part.CreateReferenceFromObject(start);end_ref=part.CreateReferenceFromObject(end)
            middle=factory.AddNewPointBetween(start_ref,end_ref,.5,1);support.AppendHybridShape(middle)
            control=factory.AddNewPointCoord(*rotate(vector(offsets[index])))
            control.PtRef=part.CreateReferenceFromObject(middle)
            control.Name='B60_DemoControl_'+str(index)+'_'+str(k);support.AppendHybridShape(control);part.Update()
            directions=[]
            for normal in normals[index:index+2]:
                sense=dot(normal,chord)
                if abs(sense)<1e-8:raise ValueError('Demo section normal cannot determine spline direction')
                directions.append(factory.AddNewDirectionByCoord(*[v if sense>0 else -v for v in normal]))
            spline=factory.AddNewSpline();spline.SetClosing(0)
            spline.AddPointWithConstraintExplicit(start_ref,directions[0],tension,1,None,0.0)
            spline.AddPoint(part.CreateReferenceFromObject(control))
            spline.AddPointWithConstraintExplicit(end_ref,directions[1],tension,1,None,0.0)
            spline.Name='B60_DemoSpline_'+str(index)+'_'+str(k);support.AppendHybridShape(spline);part.Update()
            guides.append(path(spline))
            guide_length+=doc.GetWorkbench('SPAWorkbench').GetMeasurable(part.CreateReferenceFromObject(spline)).Length
        patches=[perimeters[index],perimeters[index+1]]
        patches.extend([[perimeters[index][k],guides[(k+1)%4],perimeters[index+1][k],guides[k]] for k in range(4)])
        connections[str(index+4)]=patches
    result=create(doc,{'connections':connections,'join_tolerance_mm':parameters['join_tolerance_mm']})
    result.update(guide_length_mm=guide_length,fixture_only=True)
    return result


def create(doc, parameters):
    """source副本中已具备样条边界；调用方负责保存，失败时不产生有效阶段资产。"""
    if set(parameters) != {'connections', 'join_tolerance_mm'}:
        raise ValueError('Surface spoke requires connections and explicit join_tolerance_mm')
    tolerance = parameters['join_tolerance_mm']
    if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)) or not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError('Explicit positive finite join tolerance required')
    connections = parameters['connections']
    if not isinstance(connections, dict) or not connections or set(connections)-{'4', '5'}:
        raise ValueError('Name the supplied connection shells 4 and/or 5')
    part = doc.Part
    # 先解析全部边界，缺项不得在创建了一半的模型上继续。
    shells = {}
    for name, patches in connections.items():
        if not isinstance(patches, list) or len(patches) < 2:
            raise ValueError('Connection requires explicit surface regions: '+name)
        shells[name] = []
        for paths in patches:
            if not isinstance(paths, list) or not paths:
                raise ValueError('Fill region boundaries are missing: '+name)
            shells[name].append([part.CreateReferenceFromObject(resolve_object(part, path)) for path in paths])
    for collection in (part.Bodies, part.HybridBodies):
        if any(collection.Item(i).Name == 'B60_SurfaceSpoke' for i in range(1, collection.Count+1)):
            raise ValueError('Surface spoke output name already exists in source')
    body = part.Bodies.Add(); body.Name = 'B60_SurfaceSpoke'; part.MainBody = body
    support = part.HybridBodies.Add(); support.Name = 'B60_SurfaceSpoke'
    factory = part.HybridShapeFactory
    results = {}
    for name, patches in shells.items():
        surfaces = []
        for index, boundaries in enumerate(patches, 1):
            fill = factory.AddNewFill()
            for reference in boundaries: fill.AddBound(reference)
            fill.Name = 'B60_Fill_'+name+'_'+str(index)
            support.AppendHybridShape(fill); part.Update()
            surfaces.append(part.CreateReferenceFromObject(fill))
        joined = factory.AddNewJoin(surfaces[0], surfaces[1])
        for reference in surfaces[2:]: joined.AddElement(reference)
        joined.SetConnex(True); joined.SetManifold(True); joined.SetDeviation(tolerance)
        joined.Name = 'B60_Join_'+name
        support.AppendHybridShape(joined); part.Update()
        part.InWorkObject = body
        closed = part.ShapeFactory.AddNewCloseSurface(part.CreateReferenceFromObject(joined))
        closed.Name = 'B60_CloseSurface_'+name
        part.Update()
        results[name] = {'fill_count': len(surfaces), 'join': joined.Name, 'solid': closed.Name}
    measured = doc.GetWorkbench('SPAWorkbench').GetMeasurable(part.CreateReferenceFromObject(body))
    volume = float(measured.Volume)*1e9
    if not math.isfinite(volume) or volume <= 0:
        raise ValueError('Closed connection has no positive finite volume')
    return {'volume_mm3': volume, 'area_mm2': float(measured.Area)*1e6,
            'construction': 'fill_join_close_surface', 'connections': results,
            'join_tolerance_mm': tolerance}
