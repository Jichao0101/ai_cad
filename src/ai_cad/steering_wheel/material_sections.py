"""1124 知识树各位置的材料依据和验收缺项。偏置读回与实体厚度分开。"""
import math


ROWS={'Q01':13,'Q02':14,'Q03':15,'Q04':42,'Q05':44,'Q06':45,'Q07':81,'Q08':83}
GAPS={
    'Q01':'相对轮圈中心，V13 取轮毂中心，W13 取管柱中心。中心对象和 X 向或空间距离待确认。',
    'Q02':'缺少 3/9 点辐条检查区、截面方向和最小值搜索口径。',
    'Q03':'主脱模方向、排除区域和曲面检查范围未定义。',
    'Q04':'最终包覆的向内判定、分层边界和距离等值或下限规则未定。',
    'Q05':'H/L44 与 T/W44 的对象和符号冲突，仅核对偏置绝对值。',
    'Q06':'缺发泡层真实内外边界。底部预留只能核对中性面构造。',
    'Q07':'底罩选区、比较对象和构造偏置与成品间距的关系未定。',
    'Q08':'S83 标记 No，规则列仍列出包覆。面域和检查对象未定。',
}


def stack(cell):
    if cell not in ('V42','V44','V83'):
        raise ValueError('该位置没有三层材料依据')
    # 三处各自的样件配方，任何单处任务修改均不传播到其他部位。
    layers={'leather':1.2,'mat':2.,'foam':3.}
    return dict(cell=cell,layers_mm=layers,total_mm=math.fsum(layers.values()))


def construction_checks(item):
    """单独统计知识树样件的构造复核，不能充当材料实体的 DS 通过项。"""
    identity=item['id']
    result=[]
    def add(label,expected,actual):
        if type(actual) not in (int,float) or not math.isfinite(actual):
            return
        result.append(dict(name=label,expected_mm=expected,actual_mm=actual,
                           deviation_mm=actual-expected,consistent=abs(actual-expected)<=1e-6))
    if identity=='Q05':
        evidence=item['offset_evidence']
        if len(evidence)==1 and evidence[0]['reopened_verified'] and evidence[0]['signed_offsets_mm']:
            for i,x in enumerate(evidence[0]['signed_offsets_mm'],1):
                add(f'6 点偏置 {i} 绝对值',stack('V44')['total_mm'],abs(x))
    if identity=='Q06':
        data=item.get('construction_readback',{})
        if data.get('technical_consistency') is True:
            add('底部预留',3.,data.get('bottom_reserve_mm'))
            add('中性面位置',3.+8.4/2,data.get('neutral_to_base_mm'))
            for i,x in enumerate(data.get('cap_offsets_from_neutral_mm',[]),1):
                if type(x) in (int,float):
                    add(f'端面 {i} 至中性面',8.4/2,abs(x))
    if identity=='Q04':
        evidence=item['measurement_evidence']
        if len(evidence)==1 and evidence[0].get('reopened_verified'):
            actual=evidence[0]['measurement'].get('configuration',{}).get('layers_mm',{})
            for key,target in stack('V42')['layers_mm'].items():
                add({'leather':'12 点皮革配置','mat':'12 点垫层配置','foam':'12 点发泡配置'}[key],
                    target,actual.get(key))
    return result


def cover_offset_magnitude(foam_mm):
    # T81 仅给出底罩本区厚度与偏置幅值的关系。
    if type(foam_mm) not in (int, float) or not 0 < foam_mm < math.inf:
        raise ValueError('底罩发泡厚度必须是有限正数')
    return float(foam_mm)


def audit(groups, *, cover_foam_mm=None, sample=False):
    rows=[]
    for item in groups:
        key=item['id']
        cell={'Q04':'V42','Q05':'V44','Q08':'V83'}.get(key)
        row=dict(id=key,row=ROWS[key],tree_ds_flag=key!='Q08',scope='知识树 1124',
                 skipped_decision=GAPS[key],construction=construction_checks(item))
        if cell:
            row['sample_stack']=stack(cell)
        if key=='Q07':
            value = cover_foam_mm
            if value is None and sample:
                value = 3.
            if value is not None:
                row['offset_magnitude'] = dict(
                    source='用户本次指定' if cover_foam_mm is not None else 'T81 样件',
                    foam_mm=value, magnitude_mm=cover_offset_magnitude(value), applied=False)
            else:
                row['missing_input'] = '缺少本件底罩区域发泡厚度，跳过偏置幅值计算。'
        rows.append(row)
    return rows
