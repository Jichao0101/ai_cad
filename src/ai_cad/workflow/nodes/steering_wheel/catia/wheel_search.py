"""整轮体积目标。只对完成桥接和镜像的实体计分。"""
from ai_cad.operators.cad.construction import ops
import math
from uuid import uuid4
from . import clearance, middle_search, reference_spoke, reference_spoke_bridges as bridges
from .cad_documents import acquire_document, record_wheel_trial


def measure(doc, other, face, switch):
    part=doc.Part
    body=part.MainBody
    if not part.IsUpToDate(body):
        raise ValueError('整轮组合未更新')
    spa=ops().metrology(doc)
    volume=float(spa.GetMeasurable(ops().references(part)(body)).Volume)*1e9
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


def contact_candidate(rows, limits):
    """仅供无指定间距的试建。保留距 A 面的技术分离条件，单独标注开关侧未通过。"""
    usable = [r for r in rows if r.get('bridge_supports')=='verified' and 'wheel' in r
              and math.isfinite(r['wheel']['volume_mm3']) and r['wheel']['volume_mm3']>0
              and math.isfinite(r['wheel']['A面']) and r['wheel']['A面']>=limits['A面']
              and 0<=r['wheel']['开关包络']<limits['开关包络']]
    return max(usable,key=lambda r:(r['wheel']['开关包络'],r['wheel']['volume_mm3']),default=None)


def _evaluate_copy(app,other,path,baseline,params,row,face,switch,index,total):
    # 每轮从同一份已保存的定位体字节创建临时文件。仅在确认文档关闭后移除本轮文件。
    trial=path.with_name('trial-'+uuid4().hex+'.CATPart')
    with trial.open('xb') as stream:
        stream.write(baseline)
    def progress(phase):
        record_wheel_trial(index,total,trial.name,phase,row)
    progress('opening')
    with acquire_document(app,'Open',trial.resolve()) as doc:
        progress('position')
        middle_search.set_position(doc,row,params)
        try:
            bridges.verify_middle_supports(doc,params['middle_supports'])
        except ValueError as exc:
            row['rejected']=str(exc)
        else:
            row['bridge_supports']='verified'
            progress('bridging')
            for group in params['wheel_groups']:
                bridges.create_splines(doc,group)
                bridges.create_fills(doc,group)
                bridges.close_bridge(doc,group)
            doc.Part.Update()
            reference_spoke.assemble_spokes(doc)
            progress('measuring')
            row['wheel']=measure(doc,other,face,switch)
        progress('closing')
    trial.unlink()
    progress('closed')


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
    candidates=[c for c in [search['initial'],*search['trials']]
                if middle_search.meets_limits(c,params['middle_limits_mm'])]
    if candidates:
        baseline=path.read_bytes()
        with acquire_document(app,'NewFrom',(folder/source['file']).resolve()) as other:
            for index,candidate in enumerate(candidates,1):
                row=dict(candidate)
                rows.append(row)
                _evaluate_copy(app,other,path,baseline,params,row,face,switch,index,len(candidates))
    best=select(rows,limits)
    if best is None and params.get('allow_contact_preview'):
        best=contact_candidate(rows,limits)
        if best is not None:
            return dict(search,status='preview',contact_preview=True,selected=best)
    if best is None:
        return dict(search,status='wheel_limits_not_met')
    return dict(search,status='eligible',selected=best)


def verify(actual, expected, limits, *, contact_preview=False):
    if contact_preview:
        if not contact_candidate([dict(bridge_supports='verified',wheel=actual)],limits):
            raise ValueError('重开试验组合的距离状态发生变化')
    elif not middle_search.meets_limits(actual,limits):
        raise ValueError('重开整轮未满足间距约束')
    for key in ('A面','开关包络','volume_mm3'):
        if not math.isclose(actual[key],expected[key],abs_tol=1e-5,rel_tol=1e-8):
            raise ValueError('整轮重开与候选读数不一致：'+key)
