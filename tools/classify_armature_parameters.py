"""以 1124 工作簿、人工复核和产品定义生成参数登记表。仅供审计，不作为执行输入。"""
import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAD = ROOT/'src/ai_cad/steering_wheel'
MIG = ROOT/'migration'
WORKFLOW = CAD/'workflows/reference_generated_armature_flow.json'
DEST = MIG/'parameter-register.csv'
HEADER = ('来源','定位','工序或检查','名称','记录值或默认值','单位','历史分类','历史可改性','原记录与未决事项',
          '取值方式','来源状态','依据用途','已查出处','适用条件或缺项','实现对照')
LOCK = '随构造固定'
TRIAL = '仅明确试验'
AUTO = '按规则自动'
READ = '只读'
PENDING = '待定义'
PUBLIC = {
    'reference_offset_mm':('搜索辅助量',AUTO,'0027，9 点同侧最大投影加最长边，再核对 A 面极值'),
    'guide_extension_mm':('搜索辅助量',AUTO,'0039–0040，分别求交并检查跨面，显式总长优先'),
    'section9_offset_mm':('截线辅助偏置',TRIAL,'0049，未确认材料关系，轮廓相切基准为原交线'),
    'draft_second_angle_deg':('工艺条件',TRIAL,'0120，区域和工艺允许范围待定'),
    'first_spline_start_tension':('曲面形状',TRIAL,'0083，仅第一条起点开放，连接与连续性另验'),
    'baffle_thickness_mm':('材料试算','知识树初值或试验','V45，预留加半厚定位，双侧凸台及辐板段壁厚各取半厚'),
}
for clock in ('9','12','6'):
    PUBLIC[f'section{clock}_width_mm']=('截面宽度',TRIAL,'L42–L44 共用样件初值，13 mm 选值规则未录到，允许按本次试验独立改宽')
for layer in ('leather','mat','foam'):
    PUBLIC[f'section12_{layer}_mm']=('材料试算','知识树初值或试验','V42，三层相加，符号取 W42，不传递至 6 点或桥接区')


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def review():
    rows={}
    for line in (MIG/'parameter-review.md').read_text(encoding='utf8').splitlines():
        if not re.match(r'^\| \d',line):
            continue
        spans,steps,kind,reason=map(str.strip,line.split('|')[1:-1])
        for part in spans.split(','):
            bounds=list(map(int,part.split('–')))
            for i in range(bounds[0],bounds[-1]+1):
                if i in rows:
                    raise ValueError(f'重复明细 {i}')
                rows[i]=(steps.split(','),kind,reason)
    return rows


def authority(row):
    if row in (69,72,107,121,122):
        return READ
    if row in (55,73,84,150):
        return TRIAL
    if row in (31,34,35,44,45,46,47,48,49,106,109,110):
        return '自动试算'
    if row in (26,27,99,225,226,249,250) or 64<=row<=68:
        return AUTO
    if row==108:
        return '试算角或明确试验'
    if row==228:
        return '仅第二侧可试验'
    if row==102:
        return '阶段确认'
    if row in (131,132,214,216) or 93<=row<=97:
        return PENDING
    return '模板固定，适用性待核' if row not in (22,23,24,25,28,29,168,187) else LOCK


def workbook_rows(path,index):
    import openpyxl
    if hashlib.sha256(path.read_bytes()).hexdigest()!=index['workbook_sha256']:
        raise ValueError('知识树版本改变，须重新审查字段及映射')
    book=openpyxl.load_workbook(path,read_only=True,data_only=True)
    try:
        refs={d['row']:(key,d) for key,src in index['sources'].items() for d in src['details']}
        reviewed=review()
        for sheet in ('特征参数明细','参数筛选记录'):
            ws=book[sheet]
            ws.reset_dimensions()
            for i,r in enumerate(ws.iter_rows(min_row=2,values_only=True),2):
                step=str(r[1]).zfill(4)
                src=index['sources'][step]
                consumer=' / '.join(src['related_steps']) or '未接入 '+str(src['audit_target'])
                if sheet=='参数筛选记录':
                    raw=str(r[3])
                    unit=next((u for u in ('mm','deg','rad') if raw.endswith(u)),'原记录')
                    yield sheet,f'{i} / 步{step}',consumer,r[2],raw,unit,'非独立驱动',READ,r[4]
                    continue
                key,detail=refs.pop(i)
                if key!=step or detail['field']!=r[4] or int(r[0])!=src['tree_row']:
                    raise ValueError(f'知识树定位不一致 {i}')
                if detail['kind']=='reference_or_container':
                    kind,change,note='引用、容器或结果',READ,r[8] or src['purpose']
                else:
                    steps,kind,note=reviewed.pop(i)
                    if step not in steps:
                        raise ValueError(f'复核行不匹配 {i}')
                    change=authority(i)
                yield sheet,f'{i} / 步{step}',consumer,f'{r[3]} / {r[4]}',r[5] if r[5] is not None else r[7],r[6],kind,change,note
        if refs or reviewed:
            raise ValueError('知识树明细未完整覆盖')
    finally:
        book.close()


def leaves(value,path='',parent=None):
    if isinstance(value,dict):
        for key,item in value.items():
            yield from leaves(item,path+'/'+key,value)
    elif isinstance(value,list):
        for i,item in enumerate(value):
            yield from leaves(item,path+'/'+str(i),parent)
    elif type(value) in (int,float,bool):
        yield path,value,parent


def classify(step,path,parent):
    key=re.sub(r'/\d+$','',path).rsplit('/',1)[-1]
    if key in ('dimension','Dimension'):
        unit='deg' if parent['type']==6 else 'mm'
        if parent['mode']!=0:
            return unit,'测量参考',READ,'草图参考约束，不写入驱动尺寸'
        if parent['name'] in ('偏移.178','偏移.100') and step.startswith('section'):
            return unit,'宽度绑定',TRIAL,'本位置公开宽度覆盖模板值'
        return unit,'草图驱动约束',LOCK,'模板值，引用 '+str(parent['refs'])+'，适用范围待核'
    if '/expected_frame/' in path:
        return ('mm' if int(path.split('/')[-1])<3 else '方向分量'),'模板坐标系',READ,'资源中保留的样件轴系，不作为当前设计坐标输入'
    if '/points/点.' in path or '/vertices_mm/' in path or key in ('start','end','center','coordinates'):
        return 'mm','草图起始几何',LOCK,'约束求解前的模板坐标，不能代替更新后读数'
    if key=='extents':
        return 'rad','圆弧起止角',LOCK,'模板几何'
    if key=='radius':
        return 'mm','圆弧初始半径',LOCK,'约束及相切关系另验'
    if key in ('samples_mm','length_mm') and ('/edges/' in path or '/curves/' in path or '/source_edge_bindings/' in path):
        return 'mm','输入几何签名',READ,'换件后重新采集长度及采样点'
    if key in ('positive_normal','positive_y','positive_z'):
        return '方向分量','轴系约定',LOCK,'设计方向和全局坐标的对应关系待核'
    if key=='line_limits_mm':
        return 'mm','法线范围',AUTO,'根据本件投影距离确定对称线限'
    if key=='ratio':
        return '比例','分割初值','自动试算','0041–0044 原始选边弧长比例，分缝规则待核'
    if key in ('reverse','orientation','boundary_end') and step=='rim_guides':
        return '枚举','起算端与保留侧',AUTO,'按对称面、选边和端点顺序决定'
    if key in ('distance_threshold','angular_threshold','curvature_threshold','AngularTolerance','Deviation'):
        unit={'angular_threshold':'deg','AngularTolerance':'deg，接口单位待核','curvature_threshold':'比例'}.get(key,'mm')
        active=parent.get(key.replace('_threshold','_active'),parent.get('AngularToleranceMode')) if key!='Deviation' else True
        return unit,'技术容差' if active else '未启用容差',LOCK,'由几何算子使用，不参与产品优化'
    if key in ('position_u_mm','position_v_mm','length_mm') and path.startswith('/middle/'):
        rule={'position_u_mm':'9 点侧半径 × 70%','position_v_mm':'基准至 A 面高度 × 60%','length_mm':'25 mm 为录像试算值，仅填充目标下局部加长'}
        return 'mm','中间段搜索变量','自动试算',rule[key]
    if path.startswith('/middle/start_mm/') or path.startswith('/middle/end_mm/'):
        return 'mm','派生坐标',AUTO,'起点 (−u,v)，终点加 (L cosθ,−L sinθ)'
    if key=='offsets_mm':
        return 'mm','6 点方向冲突',PENDING,'V44 仅核绝对值，C07 符号需试验依据'
    if key=='tension':
        return '比例','曲面张力',LOCK,'未开放的样条端点保持模板张力'
    if key in ('angle_deg','draft_angle_deg','draft_second_angle_deg'):
        return 'deg','取角初值' if path=='/middle/angle_deg' else '拔模设置',LOCK,'角度依据待核，不替代区域测角'
    if key in ('depth_mm','pocket_depth_mm','pad_half_length_mm','extrude_begin_mm','extrude_end_mm','begin_mm','end_mm'):
        return 'mm','构造覆盖长度',LOCK,'保留体求交、薄壁或拔模支撑的覆盖范围待验证'
    if path=='/baffle/boundary_sources/baffle_width_mm':
        return 'mm','边界模板记录',READ,'实际改宽值取定位步骤顶层 baffle_width_mm，未见此字段直接驱动'
    if key in ('width_mm','baffle_width_mm'):
        return 'mm','辐板宽度','阶段确认','初始草图和定位阶段分别核对，改变时重新验证'
    if key in ('bottom_reserved_thickness_mm','foam_offset_mm'):
        return 'mm','预留或截线偏置',LOCK,'预留参加中性面推导，截线偏置单独使用，均非实体发泡厚度'
    if key in ('wall_1_mm','wall_2_mm','top_mm','bottom_mm','edge_radius_mm','edge_clearance_mm','inner_u_mm','outer_u_mm','top_offset_mm','bottom_offset_mm'):
        return 'mm','模板设计尺寸',LOCK,'待核实际输入与工艺依据，同值不推定联动'
    if key in ('edge','endpoint','report','ReportName','support') or any('/'+s+'/' in path for s in ('source_pair','pad_slots','rib_profile_reports','baffle_profile_reports')):
        return '索引','几何引用',READ,'定位对象、边或约束引用，须在本件验证唯一性'
    if key in ('propagation','complementary','federated','curvature_active','distance_active','angular_active','continuity','assemble','reverse_offset','extremum_type','allow_non_coplanar','Construction','construction','mode','type','Orientation','Side','AngleSector','orientation','closed','spline_type','tangent_interior_sense','tolerant_mode','AngularToleranceMode','Connex','Manifold','TangencyContinuity','Simplify','SuppressMode','FederationPropagation','HealingMode'):
        return '枚举或开关','算子设置',LOCK,'几何算法与方向约定，随目标工序复核'
    raise ValueError(f'未分类字段 {step} {path}')



def product_rows(definition):
    from ai_cad.steering_wheel import checks,flow
    for name,spec in definition['parameters'].items():
        consumers=[s['id']+path for s in definition['steps'] for key,path in flow._binding_paths(s['parameters']) if key==name]
        if name=='first_spline_start_tension':
            consumers.append('spoke_locators（整轮目标）')
        yield '公开参数',name,' / '.join(consumers),name,spec['default'],spec['unit'],*PUBLIC[name]
    for step in definition['steps']:
        for path,value,parent in leaves(step['parameters']):
            yield '流程内嵌',path,step['id'],parent.get('name',path.split('/')[-1]),value,*classify(step['id'],path,parent)
        for rule in checks.rules_for(step):
            for bound in ('minimum','maximum'):
                if bound in rule:
                    yield '检查规则',rule['id']+'/'+bound,step['id'],rule['measurement'],rule[bound],rule['unit'],'判据',READ,rule['source']
    for name in ('reference_rim_bridges','section9_profile','section_pair_profiles'):
        for path,value,parent in leaves(read(CAD/(name+'.json'))):
            step={'reference_rim_bridges':'rim_bridges','section9_profile':'section9_profile'}.get(name)
            if not step:
                step='section'+path.split('/')[2]+'_profile'
            yield name+'.json',path,step,parent.get('name',path.split('/')[-1]),value,*classify(step,path,parent)
    for loc,name,value,unit,kind,change,note in (
        ('0060 / 127–128','两条竖线位置','40 / 100','mm','草图驱动约束',LOCK,'相对草图竖轴，跨件适用性待核'),
        ('0060 / 129–130','两条斜线角度','10 / 10','deg','草图驱动约束',LOCK,'两侧扇区不同'),
        ('0060 / 133–134','边界圆角半径','15 / 10','mm','草图驱动约束',LOCK,'分别与关联边相切'),
        ('0060 / segments','投影线端点','见 create_baffle_boundary.segments','mm','草图起始几何',LOCK,'端点受本件投影约束'),
        ('0078','两侧薄壁','h/2','mm','关联公式',AUTO,'h 为本次辐板厚度，更新后重开复核'),
        ('0056','U 比例',0.7,'比例','经验初值',LOCK,'比例生成估计，搜索改变位置'),
        ('0056','V 比例',0.6,'比例','经验初值',LOCK,'比例生成估计，搜索改变位置'),
    ):
        yield '代码构造',loc,'spoke_locators',name,value,unit,kind,change,note
    for scope,consumer in [('中间段','spoke_locators'),('整轮','spoke_locators / switch_clearance')]:
        for target in ('A面','开关包络'):
            yield '任务约束',scope+'/'+target,consumer,scope+'最小间距','未指定时仅核技术分离','mm','用户下限','用户给定','缺少工程下限时按 1e-5 mm 核技术分离'
        yield '任务目标',scope+'/volume',consumer,scope+'填充','未启用','mm³','优化目标','用户给定','比较可行候选体积，两个填充目标互斥'
    for target in ('A面','开关包络'):
        yield '任务目标','优先增大/'+target,'spoke_locators','优先增大中间段间距','未启用','mm','优化目标','用户给定','满足下限后择优，与填充互斥'
    for key in read(CAD.parent/'capabilities.json')['engineering_checks']:
        yield '工程检查',key['source_cells'],key['id'],key['name'],key['criterion'],'见判据','工程判据',READ,key['reason']


def source_review(text):
    """从统一任务表读取唯一现行结论，按工作表明细号展开。"""
    details, checks = {}, {}
    statuses = {'依据明确','依据缺失','来源冲突'}
    section = text.split('| 明细号 | 任务号 |',1)[1].split('\n\n',1)[0]
    for line in section.splitlines()[2:]:
        span, tasks, role, status, scope, source, rule, implementation = (
            v.strip() for v in line.strip('|').split('|'))
        if status not in statuses or role not in {'固定','计算','搜索','只读'}:
            raise ValueError('缺少有效来源状态或取值方式 '+span)
        if scope not in {'技术方法','设计取值'} or not all((source,rule,tasks)):
            raise ValueError('用途、出处、规则或任务缺失 '+span)
        if implementation not in ({'已实现','实现偏差','尚未实现'} if status == '依据明确' else {'跳过'}):
            raise ValueError('来源与实施顺序不符 '+span)
        for part in span.split(','):
            nums = list(map(int,part.split('–')))
            for n in range(nums[0],nums[-1]+1):
                if n in details:
                    raise ValueError(f'重复审查明细 {n}')
                details[n] = role,status,scope,source,rule,implementation
    for line in text.splitlines():
        if re.match(r'^\| Q0[1-8] \|',line):
            key, _, rule, _, status = (v.strip() for v in line.strip('|').split('|'))
            if key in checks or status not in statuses:
                raise ValueError('检查来源无效 '+key)
            checks[key] = status,rule
    return details,checks


def audited_rows(rows, text):
    details, checks = source_review(text)
    for r in rows:
        if r[0]=='特征参数明细' and r[6]!='引用、容器或结果':
            review_fields = details.pop(int(r[1].split()[0]))
        elif r[0]=='工程检查':
            status,rule = checks.pop(r[2])
            review_fields = ('判据',status,'工程检查',r[1],rule+'。'+r[8],'跳过' if status!='依据明确' else '另核检查实现')
        else:
            review_fields = ('—',)*6
        yield (*r,*review_fields)
    if details or checks:
        raise ValueError('存在未匹配的尺寸或检查来源')


def generate(workbook,destination):
    index=read(MIG/'design-derivation-index.json')
    original=[*workbook_rows(workbook,index),*product_rows(read(WORKFLOW))]
    rows=list(audited_rows(original,(MIG/'design-tasks.md').read_text(encoding='utf8')))
    if any(len(r)!=len(HEADER) or any(x is None or x=='' for x in r) for r in rows):
        raise ValueError(next(r for r in rows if len(r)!=len(HEADER) or any(x is None or x=='' for x in r)))
    with destination.open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream,lineterminator='\n')
        writer.writerow(HEADER)
        writer.writerows(rows)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workbook',type=Path)
    parser.add_argument('--output',type=Path,default=DEST)
    args=parser.parse_args()
    generate(args.workbook,args.output)
