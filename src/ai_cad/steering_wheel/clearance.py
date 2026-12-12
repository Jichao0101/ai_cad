"""同一设计全局坐标下两个阶段实体的CATIA最小距离测量。"""
import math
from contextlib import ExitStack
from .cad_documents import acquire_document
from .inputs import resolve_object


def closest_pair(distance, first, second):
    if (type(distance) not in (int, float) or not math.isfinite(distance) or distance < 0
            or any(not isinstance(p, (list,tuple)) or len(p) != 3 for p in (first,second))
            or any(type(v) not in (int,float) or not math.isfinite(v) for p in (first,second) for v in p)):
        raise ValueError('CATIA returned invalid clearance measurements')
    if abs(math.dist(first,second)-distance)>1e-5:
        raise ValueError('Closest points disagree with minimum distance')
    return {'first_point_mm':list(first),'second_point_mm':list(second)}


def switch_observation(measured):
    distance = measured.get('minimum_distance_mm')
    if type(distance) not in (int,float) or not math.isfinite(distance) or distance < 0:
        return None
    reason = '缺少业务阈值。'
    if distance == 0:
        reason += '零距离无法区分接触和穿透。'
    result = {'name':'骨架到开关包络的最小距离','actual_mm':distance,'status':'pending','reason':reason}
    try:
        result.update(closest_pair(distance,measured.get('first_point_mm'),measured.get('second_point_mm')))
    except ValueError:
        result['reason'] += '最近点坐标缺失或与距离不符，需复核。'
    return result


def measure(app,first_path,second_path,object_paths=(None,None)):
    import pythoncom,win32com.client
    documents=[]
    with ExitStack() as owned:
        # 测量不修改产物；独立临时文档避免当前展示件/输入件与磁盘副本的标识冲突。
        for path in (first_path,second_path):
            documents.append(owned.enter_context(acquire_document(app, 'NewFrom', path)))
        references=[];objects=[]
        for doc,object_path in zip(documents,object_paths):
            if object_path is not None:
                feature=resolve_object(doc.Part,object_path)
                objects.append({'path':object_path,'feature':feature.Name})
            else:
                body=doc.Part.MainBody
                if body.Shapes.Count<1:raise ValueError('Clearance input has no solid feature; supply an explicit object binding for surface inputs')
                # 镜像等末特征可能只含增量半体；默认必须测量完整结果Body。
                feature=body
                objects.append({'body':body.Name,'feature':feature.Name,'scope':'whole_body'})
            references.append(doc.Part.CreateReferenceFromObject(feature))
        measurable=documents[0].GetWorkbench('SPAWorkbench').GetMeasurable(references[0])
        distance=float(measurable.GetMinimumDistance(references[1]))
        points=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*9)
        measurable._oleobj_.Invoke(measurable._oleobj_.GetIDsOfNames('GetMinimumDistancePoints'),0,1,0,references[1]._oleobj_,points)
        coordinates=list(points.value)[:6]
        pair = closest_pair(distance,coordinates[:3],coordinates[3:])
        return {'minimum_distance_mm':distance,**pair,
                'first_object':objects[0],'second_object':objects[1]}
