"""整轮体积目标。只对完成桥接和镜像的实体计分。"""
import math
from . import clearance, middle_search, reference_spoke, reference_spoke_bridges as bridges
from .cad_documents import acquire_document


def measure(doc, other, face, switch):
    part=doc.Part
    body=part.MainBody
    if not part.IsUpToDate(body):
        raise ValueError('整轮组合未更新')
    spa=doc.GetWorkbench('SPAWorkbench')
    volume=float(spa.GetMeasurable(part.CreateReferenceFromObject(body)).Volume)*1e9
    if not math.isfinite(volume) or volume<=0:
        raise ValueError('整轮体积无效')
    return {'volume_mm3':volume,
            'A面':clearance.measure_open((doc,doc),(None,face))['minimum_distance_mm'],
            '开关包络':clearance.measure_open((doc,other),(None,switch))['minimum_distance_mm']}


def select(rows, limits):
    eligible=[r for r in rows if 'wheel' in r and r.get('bridge_supports')!='unavailable'
              and middle_search.meets_limits(r['wheel'],limits)
              and math.isfinite(r['wheel']['volume_mm3']) and r['wheel']['volume_mm3']>0]
    return max(eligible,key=lambda r:r['wheel']['volume_mm3'],default=None)


def evaluate(app,path,folder,inputs,params,search):
    search['wheel_limits_mm']=params['wheel_limits_mm']
    if search['status'] not in ('eligible','retained'):
        return search
    limits=params['wheel_limits_mm']
    face=params['middle']['boundary']['surface_path']
    source=inputs['switch']
    switch=source['input_manifest']['objects'][params['switch_binding']]
    rows=[]
    search['wheel_trials']=rows
    search.pop('selected',None)
    with acquire_document(app,'NewFrom',(folder/source['file']).resolve()) as other:
        for candidate in [search['initial'],*search['trials']]:
            if not middle_search.meets_limits(candidate,params['middle_limits_mm']):
                continue
            row=dict(candidate)
            rows.append(row)
            with acquire_document(app,'NewFrom',path.resolve()) as doc:
                middle_search.set_position(doc,row,params)
                try:
                    bridges.verify_middle_supports(doc,params['middle_supports'])
                except ValueError as exc:
                    row['rejected']=str(exc)
                    continue
                row['bridge_supports']='verified'
                for group in params['wheel_groups']:
                    bridges.create_splines(doc,group)
                    bridges.create_fills(doc,group)
                    bridges.close_bridge(doc,group)
                doc.Part.Update()
                reference_spoke.assemble_spokes(doc)
                row['wheel']=measure(doc,other,face,switch)
    best=select(rows,limits)
    if best is None:
        return dict(search,status='wheel_limits_not_met')
    return dict(search,status='eligible',selected=best)


def verify(actual, expected, limits):
    if not middle_search.meets_limits(actual,limits):
        raise ValueError('重开整轮未满足间距约束')
    for key in ('A面','开关包络','volume_mm3'):
        if not math.isclose(actual[key],expected[key],abs_tol=1e-5,rel_tol=1e-8):
            raise ValueError('整轮重开与候选读数不一致：'+key)
