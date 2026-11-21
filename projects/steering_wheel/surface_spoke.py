"""由具名原生边界填充、合并并封闭辐条连接体；不拟合或猜测边界。"""
import math
from .inputs import resolve_object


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
