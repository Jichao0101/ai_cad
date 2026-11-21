"""从工作副本中的具名原生曲线建立法向截面和Rib。"""
import math
from . import sections
from .inputs import resolve_object
from .datum import unit,dot


def create(doc,object_path,radius=None,start_fraction=0,end_fraction=1,rectangle=None):
    import pythoncom,win32com.client
    if (radius is None)==(rectangle is None):raise ValueError('Choose circular radius or rectangle section exclusively')
    if rectangle is None:
        if isinstance(radius,bool) or not isinstance(radius,(int,float)) or not math.isfinite(radius) or radius<=0:
            raise ValueError('Section radius must be positive finite millimetres')
    else:
        width=rectangle['width_mm'];thickness=rectangle['thickness_mm']
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0 for v in [width,thickness]):
            raise ValueError('Rectangle dimensions must be positive finite millimetres')
        up=unit(rectangle['thickness_direction'])
        end_up=unit(rectangle['end_thickness_direction']) if 'end_thickness_direction' in rectangle else None
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in [start_fraction,end_fraction]) or not 0<=start_fraction<end_fraction<=1:
        raise ValueError('Guide interval must satisfy 0 <= start_fraction < end_fraction <= 1')
    part=doc.Part;guide=resolve_object(part,object_path)
    reference=part.CreateReferenceFromObject(guide);original_reference=reference
    spa=doc.GetWorkbench('SPAWorkbench')
    curve_measure=spa.GetMeasurable(reference)
    length=curve_measure.Length
    if not math.isfinite(length) or length<=1e-6:raise ValueError('Guide must have positive length')
    samples=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*9)
    curve_measure._oleobj_.Invoke(curve_measure._oleobj_.GetIDsOfNames('GetPointsOnCurve'),0,1,0,samples)
    if math.dist(samples.value[:3],samples.value[6:9])<1e-6:
        raise ValueError('Guide must be an explicitly selected open segment')
    support=part.HybridBodies.Add();support.Name='B30_NativeGuideSupport'
    factory=part.HybridShapeFactory
    source_length=length
    expected_ends=[]
    # 两个裁剪点均取自原曲线，避免第二个比例被解释为剩余段的比例。
    for label,fraction,side in [('Start',start_fraction,-1),('End',end_fraction,1)]:
        point=factory.AddNewPointOnCurveFromPercent(original_reference,float(fraction),False)
        point.Name='B40_Trim'+label;support.AppendHybridShape(point);part.UpdateObject(point)
        point_measure=spa.GetMeasurable(part.CreateReferenceFromObject(point))
        coordinates=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*3)
        point_measure._oleobj_.Invoke(point_measure._oleobj_.GetIDsOfNames('GetPoint'),0,1,0,coordinates)
        expected_ends.append(list(coordinates.value))
        if (label=='Start' and fraction>0) or (label=='End' and fraction<1):
            guide=factory.AddNewHybridSplit(reference,part.CreateReferenceFromObject(point),side)
            guide.Name='B40_TrimAfter'+label;support.AppendHybridShape(guide);part.UpdateObject(guide)
            reference=part.CreateReferenceFromObject(guide)
    curve_measure=spa.GetMeasurable(reference);length=curve_measure.Length
    curve_measure._oleobj_.Invoke(curve_measure._oleobj_.GetIDsOfNames('GetPointsOnCurve'),0,1,0,samples)
    if math.dist(samples.value[:3],expected_ends[0])>1e-6 or math.dist(samples.value[6:9],expected_ends[1])>1e-6:
        raise ValueError('Trimmed guide endpoints do not match the declared interval')
    start=factory.AddNewPointOnCurveFromPercent(reference,0.0,False)
    start.Name='B30_GuideStart';support.AppendHybridShape(start)
    plane=factory.AddNewPlaneNormal(reference,part.CreateReferenceFromObject(start))
    plane.Name='B30_GuideNormal';support.AppendHybridShape(plane);part.Update()
    measured=spa.GetMeasurable(part.CreateReferenceFromObject(plane))
    frame=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*9)
    measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames('GetPlane'),0,1,0,frame)
    # 测量平面的原点未必是曲线起点，显式读回起点替换截面中心。
    point=spa.GetMeasurable(part.CreateReferenceFromObject(start))
    coordinates=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*3)
    point._oleobj_.Invoke(point._oleobj_.GetIDsOfNames('GetPoint'),0,1,0,coordinates)
    section_frame=list(coordinates.value)+list(frame.value[3:])
    if rectangle is not None:
        x,y=section_frame[3:6],section_frame[6:9]
        normal=unit([x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]])
        projection=[v-dot(up,normal)*n for v,n in zip(up,normal)]
        if math.sqrt(dot(projection,projection))<1e-8:
            raise ValueError('Thickness direction is parallel to the guide tangent')
        y=unit(projection)
        x=[y[1]*normal[2]-y[2]*normal[1],y[2]*normal[0]-y[0]*normal[2],y[0]*normal[1]-y[1]*normal[0]]
        section_frame=list(coordinates.value)+x+y
    body=part.Bodies.Add();body.Name='B40_NativeRim'
    part.MainBody=body
    if rectangle is None:
        profile=sections.circle(doc,body,'B30_Section',section_frame,radius)
        section_measurements={'section_radius_mm':radius,'section_area_mm2':math.pi*radius**2}
    else:
        profile,_=sections.rectangle(doc,body,'B30_Section',section_frame,width,thickness)
        section_measurements={'section_width_mm':width,'section_thickness_mm':thickness,
                              'half_thickness_mm':thickness/2,'section_area_mm2':width*thickness}
    feature=sections.sweep(doc,body,profile,guide,'B40_NativeSweep')
    endpoints={'end_sections':sections.circle_end_sections(doc,reference,support,radius)} if rectangle is None else {}
    if rectangle is not None and end_up is not None:
        endpoints={'end_sections':sections.rectangle_end_sections(doc,reference,support,width,thickness,up,end_up)}
    measured=spa.GetMeasurable(part.CreateReferenceFromObject(feature))
    return {'volume_mm3':measured.Volume*1e9,'area_mm2':measured.Area*1e6,
            'guide_length_mm':length,'section_frame':section_frame,**section_measurements,**endpoints,
            'source_guide_length_mm':source_length,'start_fraction':start_fraction,'end_fraction':end_fraction,
            'expected_volume_mm3':section_measurements['section_area_mm2']*length}
