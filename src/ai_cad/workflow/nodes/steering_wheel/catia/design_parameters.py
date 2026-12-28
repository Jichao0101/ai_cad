"""工序前的确定性推导。仅使用已登记的计算，不读取文件或操作 CATIA。"""
import math

from ai_cad.domain.steering_wheel import flow
from . import section_placement
from ai_cad.domain.steering_wheel.guide_chain import shared_contour


def baffle_dimensions(spec):
    if 'plane_offset_mm' in spec:
        raise ValueError('Neutral offset is derived; plane_offset_mm is unsupported')
    h = spec['thickness_mm']
    t = spec['bottom_reserved_thickness_mm']
    if (any(type(v) not in (int, float) or not math.isfinite(v) for v in (h,t))
            or h <= 0 or t < 0 or not math.isfinite(t+h/2)):
        raise ValueError('Baffle thickness must be positive and bottom reserve nonnegative finite mm')
    return {'neutral_offset_mm': t+h/2, 'half_thickness_mm': h/2}


def wrap_total(layers):
    if (not isinstance(layers, dict) or set(layers) != {'leather', 'mat', 'foam'}
            or any(type(v) not in (int,float) or not math.isfinite(v) or v < 0 for v in layers.values())):
        raise ValueError('Wrap layers require three nonnegative finite thicknesses in mm')
    total = sum(layers[key] for key in ('leather','mat','foam'))
    if not math.isfinite(total) or total <= 0:
        raise ValueError('Wrap total must be positive finite mm')
    return total


def wrap_offsets(layers):
    total = wrap_total(layers)
    # 知识树 H42/W42 的样件方向，不能推广为任意输入的向内法向。
    return [-total, -total, -total, -total, total]


def configure_design(registered, definition, basis):
    """输入哈希用于文件完整性。几何与参数策略由当前流程决定。"""
    if registered.get('id') != 'real-design-inputs-generated-armature':
        return
    basis = dict(basis)
    cover = basis.pop('cover_foam_mm', None)
    if cover is not None:
        from ai_cad.domain.steering_wheel.material_sections import cover_offset_magnitude
        cover_offset_magnitude(cover)
    profile = basis.pop('section12_spec',None)
    if profile not in (None,'V1.1-F14-1c'):
        raise ValueError('未登记的 12 点截面规格')
    limits = basis.pop('middle_limits_mm',{})
    priority = basis.pop('middle_priority',None)
    targets = ('A面','开关包络')
    wheel=basis.pop('wheel_limits_mm',None)
    if wheel is not None:
        if (priority or set(wheel)-set(targets) or
                any(type(v) not in (float,int) or not 0<v<math.inf for v in wheel.values())):
            raise ValueError('整轮填充目标或下限无效')
        if set(limits)-set(targets) or any(type(v) not in (float,int) or not 0<v<math.inf for v in limits.values()):
            raise ValueError('中间段约束无效')
        priority='volume_mm3'
        limits={k:max(limits.get(k,0),wheel.get(k,0)) for k in targets if k in limits or k in wheel}
    if (priority not in (*targets,'volume_mm3',None) or set(limits)-set(targets)
            or any(type(v) not in (float,int) or not 0 < v < math.inf for v in limits.values())):
        raise ValueError('中间段优化目标或间距下限无效')
    # 未指定一侧仅检查数值分离，不能将此技术容差当作用户要求。
    guards = {k:1e-5 for k in targets if k not in limits} if limits or priority else {}
    for step in definition['steps']:
        if step['operation']=='reference_spoke_locators' and (limits or guards):
            for target, value in {**limits,**guards}.items():
                key = {'A面':'middle_a_gap_mm','开关包络':'middle_switch_gap_mm'}[target]
                step.setdefault('checks',[]).append(dict(id=key,measurement=key,minimum=value,
                    unit='mm',source=('技术分离容差，非 DS 或用户下限' if target in guards else
                                      '本次设计要求：辐条中间段到'+target+'最小间距'),version='1'))
        if step['operation']=='rim_guides':
            for name in ('twelve','six'):
                for suffix in ('_crossing_mm','_retained_mm'):
                    field=name+suffix
                    step.setdefault('checks',[]).append({
                        'id':'guide_'+field,'measurement':field,'minimum':1e-5,'unit':'mm',
                        'source':'0039–0044 保留段两端跨越对称面，1e-5 仅为数值容差','version':'1'})
    if wheel is not None:
        by_id={step['id']:step for step in definition['steps']}
        locator=by_id['spoke_locators']
        # 声明实际消费关系，张力改动时从整轮候选比较重新执行。
        locator['parameters']['wheel_groups']=by_id['spoke_bridges']['parameters']['groups']
        if not wheel and not limits:
            locator['checks'].append(dict(id='wheel_preview_available',measurement='wheel_preview_available',minimum=1,
                unit='boolean',source='无指定间距时仅要求可生成完整试验组合，间距单独报告',version='1'))
        else:
            locator['checks'].append(dict(id='wheel_feasible',measurement='wheel_feasible',minimum=1,
                unit='boolean',source='本次整轮约束与完整组合试算',version='1'))
    definition['design_policy'] = {
        'middle_guards_mm':guards,'wheel_limits_mm':wheel,
        'section12_spec':profile, 'cover_foam_mm':cover,
        'explicit_trials': dict(basis), 'middle_limits_mm': limits, 'middle_priority':priority,
    }


def initial_sources(definition, submitted, values):
    sources = {n:'submitted' if n in submitted else 'default' for n in values}
    policy = definition.get('design_policy', {})
    if requires_sources(definition):
        from ai_cad.domain.steering_wheel.material_sections import stack
        # 仅接受登记流程与知识树完全相符的材料试算配方。明示输入优先。
        recipe={}
        checks=definition.get('engineering_checks',[])
        if 'Q04' in checks:
            recipe.update({f'section12_{k}_mm':v for k,v in stack('V42')['layers_mm'].items()})
        if 'Q06' in checks:
            recipe['baffle_thickness_mm']=8.4
        for key,target in recipe.items():
            if sources.get(key)=='default' and values[key]==target and definition['parameters'][key]['default']==target:
                sources[key]='tree_v45' if key=='baffle_thickness_mm' else 'tree_v42'
    for key, row in policy.get('explicit_trials', {}).items():
        if (key not in flow.TRIAL_NAMES or row.get('basis') != 'explicit_trial'
                or row.get('unit') != definition['parameters'][key]['unit'] or row['value'] != values[key]):
            raise ValueError('试验参数与本次提案依据不符')
        sources[key] = 'explicit_trial'
    if requires_sources(definition):
        from .section_pair_profiles import TEMPLATE_WIDTH_MM
        for clock in ('9','12','6'):
            name = f'section{clock}_width_mm'
            if sources.get(name)=='default' and values[name]==TEMPLATE_WIDTH_MM:
                sources[name]='tree_rim_template'
    if policy.get('section12_spec')=='V1.1-F14-1c':
        if values.get('section12_width_mm') != 13.:
            raise ValueError('12 点截宽与所选 V1.1 图 1-c 不符')
        sources['section12_width_mm']='spec_f14'
    if policy.get('engineering_trial'):
        for key in ('baffle_width_mm','section9_offset_mm','draft_second_angle_deg','first_spline_start_tension'):
            if sources.get(key)=='default':
                sources[key]='reference_value'
    return sources


def embedded_fields(step):
    """仅允许按已知语义填入当前工序的缺项，路径和方向规则由服务持有。"""
    operation = step['operation']
    if operation == 'rim_guides':
        for name, label in [('twelve','12 点'),('nine','9 点'),('six','6 点')]:
            for i,cut in enumerate(step['parameters']['guides'][name]['cuts']):
                if name == 'nine':
                    prompt = f'9 点从靠 12 点端起算的第 {i+1} 个分割比例（保留两点之间，第 1 个小于第 2 个）'
                else:
                    prompt = f'{label}从跨面端起算的保留比例（按原始选边弧长，0 到 1 之间）'
                yield f'{name}_cut_{i+1}',prompt,'ratio',('guides',name,'cuts',i,'ratio')
    elif operation=='section_pair_offsets' and step['parameters']['clock']=='6':
        for i in range(5):
            yield f'section6_signed_{i+1}',f'6 点第 {i+1} 条曲线带符号偏置（C07 待定）','mm',('offsets_mm',i)
    elif operation=='reference_spoke_locators':
        for key,label,unit in [('position_u_mm','中间段起点到竖轴距离','mm'),
                               ('position_v_mm','中间段起点到横轴距离','mm'),
                               ('angle_deg','中间段直线与草图横轴夹角','deg')]:
            yield 'middle_'+key,label,unit,('middle',key)


def apply_embedded(step, values, trials):
    records = {}
    for key,label,unit,path in embedded_fields(step):
        if key not in trials:
            continue
        node = values
        for component in path[:-1]:
            node = node[component]
        value = trials[key]
        if type(value) not in (int,float) or not math.isfinite(value):
            raise ValueError('请填写有限数值')
        if key.startswith('middle_position') and value <= 0:
            raise ValueError('定位距离须大于零')
        if key=='middle_angle_deg' and not 0 < value < 90:
            raise ValueError('当前草图仅支持向右下方倾斜的锐角')
        node[path[-1]]=value
        records[key]={'value':value,'unit':unit,'label':label,'origin':'explicit_trial',
                      'targets':['/'+ '/'.join(map(str,path))]}
    if records and step['operation']=='reference_spoke_locators':
        spec = values['middle']
        if all('middle_'+k in trials for k in ('position_u_mm','position_v_mm','angle_deg')):
            x,y = -spec['position_u_mm'],spec['position_v_mm']
            radians = math.radians(spec['angle_deg'])
            spec['start_mm']=[x,y]
            spec['end_mm']=[x+math.cos(radians)*spec['length_mm'],y-math.sin(radians)*spec['length_mm']]
    return records


def validate_embedded(state, changes):
    from . import rim_guides, section_pair_offsets, reference_spoke
    step=next(s for s in state['flow']['steps'] if s['id']==state['pending_parameter']['step'])
    if missing_trial(state,step)!=state['pending_parameter']:
        raise ValueError('当前缺项已变化')
    values=flow.resolve(step['parameters'],state['parameters'])
    trials={**_estimated_values(middle_estimates(state,step)),**state.get('embedded_trials',{}),**changes}
    apply_embedded(step,values,trials)
    if set(changes) <= section_placement.TRIALS.keys():
        observation = state['outputs'][step['inputs']['source']]['measurements']['placement']
        section_placement.derive(observation,trials,partial=True)
    elif 'guide_margin_mm' in changes:
        value = changes['guide_margin_mm']
        if type(value) not in (int,float) or not math.isfinite(value) or value <= 1e-5:
            raise ValueError('沿曲线的试验余量须为大于数值容差的有限正数')
    elif step['operation']=='rim_guides':
        # 同一条曲线两个比例需一起校验。未指定的上限不应用样件值限制本次下限。
        basis=state.get('outputs',{}).get(step['inputs'].get('source'),{}).get('measurements',{})
        if 'nine_cut_1' in changes:
            if not 0 < changes['nine_cut_1'] < 1:
                raise ValueError('分段比例应在 0 和 1 之间')
        else:
            if 'origin_mm' in basis and 'y' in basis:
                guide_trim_plan(basis,values['guides'])
            rim_guides.validate(values)
    elif step['operation']=='section_pair_offsets':
        section_pair_offsets.validate(values)
    elif step['operation']=='reference_spoke_locators':
        reference_spoke.validate_locator_parameters(values)
    else:
        raise ValueError('未登记的试验项')


def _use_margin(state, step):
    if (step['operation']!='rim_guides' or 'design_policy' not in state['flow']
            or 'freeze' in state['flow'].get('parameters',{}).get('guide_extension_mm',{})
            or state['parameter_sources'].get('guide_extension_mm') in ('explicit_trial','revision')):
        return False
    basis=state.get('outputs',{}).get(step['inputs'].get('source'),{}).get('measurements',{})
    return 'origin_mm' in basis and 'y' in basis


def middle_estimates(state, step):
    """0056 的经验起点，仅供试算。实测基准与采用值分别留存。"""
    if (step['operation'] != 'reference_spoke_locators'
            or 'design_policy' not in state['flow']
            or step['parameters'].get('middle',{}).get('support_binding',{}).get('frame_axes') != ['y','z']):
        return {}
    datums = [s for s in state['flow']['steps'] if s['operation']=='native_datum']
    if len(datums)!=1:
        return {}
    record = state.get('outputs',{}).get(datums[0]['output'],{})
    basis = record.get('measurements',{})
    if not basis.get('reopened_verified') or not record.get('sha256'):
        return {}
    rule = record.get('design_decision',{}).get('derived',{})
    if rule.get('target')!='line_limits_mm':
        return {}
    radius = basis.get('local_basis',{}).get('nine_y_mm',rule['operands_mm']['signed_seed'])
    # 当前草图起点固定在负 Y 侧，正侧样件须另行确认映射。
    if not math.isfinite(radius) or radius >= 0:
        return {}
    def estimate(label, length, ratio):
        return dict(label=label, basis_sha256=record['sha256'], length_mm=length,
                    ratio=ratio, estimate_mm=length*ratio)
    result = {'middle_position_u_mm':estimate('9 点侧极值到对称面', -radius, .7)}
    height = basis.get('middle_height',{})
    h = height.get('height_mm')
    if height.get('status')=='measured' and type(h) in (int,float) and math.isfinite(h) and h>0:
        result['middle_position_v_mm']=estimate('基准面至 A 面沿轴向最高点', h, .6)
    return result


def _estimated_values(estimates):
    return {key: item['estimate_mm'] for key,item in estimates.items()}


def guide_seeds(state, step):
    # 0041–0044 只给出样件比例，按本件原始弧长试算，分缝设计仍待验证。
    if step['operation'] != 'rim_guides' or 'design_policy' not in state['flow']:
        return {}
    basis = state.get('outputs',{}).get(step['inputs'].get('source'),{}).get('measurements',{})
    if not {'origin_mm','y'} <= basis.keys():
        return {}
    return {key:step['parameters']['guides'][path[1]]['cuts'][path[3]]['ratio']
            for key,_,_,path in embedded_fields(step)}


def angle_seed(state,step,estimates):
    policy=state['flow'].get('design_policy',{})
    if (step['operation']=='reference_spoke_locators' and (policy.get('middle_limits_mm') or policy.get('middle_priority'))
            and {'middle_position_u_mm','middle_position_v_mm'} <= estimates.keys()):
        return {'middle_angle_deg':step['parameters']['middle']['angle_deg']}
    return {}


# 对照 1124 版特征参数明细。整组规则缺失时，单个试验数值无法授权其余草图或工艺值。
_SOURCE_GAPS = {
    'section6_offsets': ('93–97','6 点包覆的对象及符号冲突，待 C07.4 裁决'),
    'baffle_profile': ('100–102','辐板安装定位与边界宽度规则缺失'),
    'baffle_solid': ('227–228','辐板圆角与拔模工艺范围缺失'),
    'baffle_assembly': ('102','辐板宽度与接口安装边界的适配规则待核'),
    'spoke_locators': ('104–106、108、110、112、114–115、117–120、123–130、133–136、238、242–243、245、252',
                       '辐条上下延伸与水平段量法冲突，边界、壁厚、拔模和搜索规则不完整'),
    'spoke_bridges': ('150–161、169–180','张力可调范围及连续性判据未确定'),
}


def requires_sources(definition):
    return definition.get('id') == 'real-design-inputs-generated-armature' and (
        'design_policy' in definition or 'input_snapshot' in definition)


_TRIAL_METHODS = {
    'section6_offsets': '逐条采用本次带符号偏置，缺少指定值时沿用样件参考，核对 6 点物理侧和层厚。C07.4 未裁决。',
    'baffle_profile': '上下边距参考样件 45、66 mm，轮廓宽度未指定时参考 0053 偏移.403 的 60 mm。中性面按底部预留加半厚构建，核对安装边界。',
    'baffle_solid': '圆角参考样件 5 mm，拔模按本次设置，复核工艺半径、脱模向和局部干涉。',
    'baffle_assembly': '沿用本轮辐板草图实测宽度组合，复核接口宽度和定位体位置。',
    'spoke_locators': '沿用样件边界角、退距及壁厚构造。中间段定位见本次估算或试验值，核对投影边、厚度和开关间隙。',
    'spoke_bridges': '按当前端点和切向生成桥接，采用本次张力。复核连续性、封闭及最小截面。',
}


def trial_notice(definition, step):
    key = step['id']
    if definition.get('design_policy', {}).get('engineering_trial') and key in _TRIAL_METHODS:
        rows, reason = _SOURCE_GAPS[key]
        method = _TRIAL_METHODS[key]
        return dict(rows=rows, reason=reason, method=method)


def source_issue(definition, step):
    if not requires_sources(definition):
        return None
    gap = _SOURCE_GAPS.get(step['id'])
    if gap and not trial_notice(definition, step):
        rows, reason = gap
        return dict(category='design_source', binding=step['id'], rows=rows,
                    message=f'{reason}（明细 {rows}）。已保留上游产物，待补齐规则后再构建。')


def reference_values(state, step):
    # 仅用于工程试建。来源见 migration/g3-derived-centers.json 和当前流程的偏置记录。
    if not state['flow'].get('design_policy',{}).get('engineering_trial'):
        return {}
    if step['id'] in ('section9_profile','section12_profile','section6_profile'):
        return dict(center12_u_mm=-166.5, center12_v_mm=97., center9_v_mm=97.,
                    center6_v_mm=97., seam_drop_mm=0.)
    if step['id']=='section6_offsets':
        return {f'section6_signed_{i+1}':v for i,v in enumerate(step['parameters']['offsets_mm'])}
    if step['operation']=='reference_spoke_locators':
        return {'middle_angle_deg':step['parameters']['middle']['angle_deg']}
    return {}


def missing_trial(state, step):
    definition = state['flow']
    strict = requires_sources(definition)
    if not strict and 'design_policy' not in definition:
        return None
    for key,_ in flow._binding_paths(step['parameters']):
        if key not in flow.TRIAL_NAMES or state['parameter_sources'][key] in ('explicit_trial','revision','tree_v42','tree_v45','spec_f14','tree_rim_template','reference_value'):
            continue
        if 'freeze' in definition['parameters'][key]:
            continue
        if key == 'guide_extension_mm' and _use_margin(state, step):
            continue
        if key == 'reference_offset_mm' and _search_edges(state, step):
            continue
        spec = definition['parameters'][key]
        return {'step':step['id'], 'parameter':key, 'label':flow.TRIAL_NAMES[key][0],
                'unit':spec['unit'], 'reason':'该输入缺少取值依据，样件数值仅供对照。'}
    fallback=reference_values(state,step)
    if step['id']=='section9_profile':
        source = state['outputs'][step['inputs']['source']]['measurements']
        observation = source['placement']
        for key in section_placement.required(observation):
            if key not in state.get('embedded_trials',{}) and key not in fallback:
                if key.startswith('center12_'):
                    reason = '12 点未识别出唯一闭合圆或椭圆，非标准轮廓的中心定义待补。'
                elif key=='seam_drop_mm':
                    reason = '分缝配置未提供，确认本次采用的下移量。'
                else:
                    reason = 'L1 只确定距离，仍需本次截面中心的竖向基准。'
                return dict(step=step['id'],parameter=key,unit='mm',embedded=True,
                            label=section_placement.TRIALS[key],reason=reason+'仅用于本次试验。')
    estimates = {**middle_estimates(state,step),**guide_seeds(state,step)}
    estimates.update(angle_seed(state,step,estimates))
    for key,label,unit,_ in embedded_fields(step):
        if key not in state.get('embedded_trials',{}) and key not in estimates and key not in fallback:
            request = {'step':step['id'],'parameter':key,'label':label,'unit':unit,'embedded':True,
                       'reason':'当前缺少已确认的设计推导关系，仅记录本次试验，不判定 DS。'}
            if key=='middle_angle_deg':
                request['reason'] = '底罩 A 面相对 XOY 的取角位置待定，请指定本次试验角度。'
            return request
    return None

def crossing_measurements(basis, guides, parameters):
    """根据重开后的保留段端点检查跨面。异侧证明存在交点，不推断唯一性和余量。"""
    from .datum import dot, unit, vector
    p, n = vector(basis['origin_mm']), unit(basis['y'])
    def signed(point):
        return dot([x-y for x,y in zip(vector(point),p)],n)
    nine = guides['nine']['samples_mm']
    sides = [signed(nine[i:i+3]) for i in (0,3,6)]
    tol = 1e-5
    if not all(math.isfinite(v) for v in sides) or (min(sides)<=tol and max(sides)>=-tol):
        raise ValueError('9 点保留段未确定唯一侧向')
    sign = 1 if min(sides)>0 else -1
    result = {}
    for name in ('twelve','six'):
        index = int(parameters['guides'][name]['cuts'][0]['reverse'])
        samples = guides[name]['samples_mm']
        ends = [sign*signed(samples[:3]),sign*signed(samples[6:])]
        if not all(math.isfinite(v) for v in ends):
            raise ValueError('无效的引导线端点')
        result[name+'_crossing_mm'] = -ends[index]
        result[name+'_retained_mm'] = ends[1-index]
    return result


def _search_edges(state, step):
    """方向取自本次选边，即使偏距被冻结或由用户指定。"""
    definition = state['flow']
    if (step['operation'] != 'native_reference_distance'
            or 'design_policy' not in definition):
        return None
    source = state.get('outputs', {}).get(step['inputs'].get('source'), {})
    if not source.get('measurements'):
        return None
    guides = next((s for s in definition['steps'] if s['operation']=='rim_guides'), None)
    return guides and guides['parameters']['guides']['nine']['edges']


def _nine_projection(symmetry, edges, shared=False):
    from .datum import dot, unit, vector
    from .inputs import InputSelectionError
    p = vector(symmetry['point_mm'])
    n = unit(symmetry['normal'])
    def signed(point):
        return dot([x-y for x,y in zip(vector(point),p)],n)
    samples = [signed(e['samples_mm'][i:i+3]) for e in edges for i in (0,3,6)]
    tol = 1e-5
    if shared:
        # 连续半圈两端允许落在对称面。用各边内部采样定侧，端点另查越界。
        mids = samples[1::3]
        if (not mids or not all(map(math.isfinite,samples))
                or min(mids) <= tol and max(mids) >= -tol):
            raise InputSelectionError('nine','连续半圈内部采样未落在对称面同侧')
        side = 1 if min(mids)>0 else -1
        if min(side*x for x in samples) < -.001:
            raise InputSelectionError('nine','连续半圈越过对称面，请核对选区')
        return signed,samples,side
    if (not samples or not all(math.isfinite(x) for x in samples)
            or min(samples) <= tol and max(samples) >= -tol):
        raise InputSelectionError('nine','9 点引导边未唯一确定对称面的一侧，请复核选区。')
    return signed, samples, 1 if min(samples)>0 else -1


def search_offset(symmetry, edges, shared=False):
    """0027 的试探面。距任一端点的投影增量至多为边长，整张 A 面另由极值和 SPA 核对。"""
    from .inputs import InputSelectionError
    _, samples, side = _nine_projection(symmetry, edges, shared)
    lengths = [e.get('length_mm') for e in edges]
    for edge, length in zip(edges, lengths):
        points = edge['samples_mm']
        if (type(length) not in (int,float) or not math.isfinite(length) or length <= 1e-5
                or len(points) != 9 or math.dist(points[:3], points[6:]) > length + 1e-5):
            raise InputSelectionError('nine','9 点引导边的长度与端点不符，自动识别未通过。')
    radius = max(side*v for v in samples)
    offset = radius + max(lengths)
    if not math.isfinite(offset) or offset <= radius:
        raise InputSelectionError('nine','无法从选区确定外侧搜索距离。')
    return {'target':'offset_mm', 'rule':'nine_projection_plus_longest_edge', 'source':'0027',
            'operands_mm':{'max_projection':radius,'longest_edge':max(lengths)},
            'side':side,'value_mm':offset}


def origin_span(symmetry, distance, edges, shared=False):
    """用 9 点选区确定半空间。以种子为中心的对称线限不依赖 CATIA 法向符号。"""
    from .inputs import InputSelectionError
    signed, samples, side = _nine_projection(symmetry, edges, shared)
    tol = 1e-5
    seed, projection = distance['surface_point_mm'], distance['plane_point_mm']
    radius = side*signed(seed)
    offset = side*signed(projection)
    gap = distance['minimum_distance_mm']
    if (not all(math.isfinite(v) for v in [radius,offset,gap,distance['offset_mm'],*samples])
            or radius <= tol or gap <= tol or offset <= radius
            or max(side*v for v in samples)>radius+tol
            or abs(offset-distance['offset_mm'])>tol or abs(offset-radius-gap)>tol
            or abs(math.dist(seed,projection)-gap)>tol):
        raise InputSelectionError('nine','最近点、搜索辅助面或最短距离与 9 点选区不一致，请复核方向和基准偏置。')
    return {'target':'line_limits_mm','rule':'symmetric_span_to_plane','source':'0027–0030',
            'operands_mm':{'signed_seed':side*radius,'signed_offset':side*offset,'gap':gap},
            'value_mm':[-radius,radius]}


def guide_trim_plan(basis, guides):
    """0041–0047。端点沿已定向的链排列，投影越靠外，越接近跨面侧。"""
    from ai_cad.domain.steering_wheel.guide_chain import chain_geometry
    from .inputs import InputSelectionError
    from .rim_guides import _interval
    shared = shared_contour(guides)
    signed, _, side = _nine_projection(
        dict(point_mm=basis['origin_mm'],normal=basis['y']),guides['nine']['edges'],shared)
    plan = {}
    for name in ('twelve','nine','six'):
        spec = guides[name]
        _, tips = chain_geometry(spec['edges'])
        distances = [side*signed(p) for p in tips]
        cuts = spec['cuts']
        if not all(math.isfinite(d) for d in distances):
            raise InputSelectionError(name,'无法确定引导端点与对称面的位置关系')
        if name == 'nine':
            if len(cuts)!=2 or spec['extension'] is not None:
                raise ValueError('9 点保留两分割点之间的中段')
            # clock_chains 将上端定为靠 12 点的一端，两位置共用同一弧长原点。
            for cut,orientation in zip(cuts,(-1,1)):
                cut.update(reverse=False,orientation=orientation)
            start = 0
        else:
            if len(cuts)!=1 or spec['extension'] is None:
                raise ValueError('跨面段需要一个分割点及延伸端')
            if shared:
                from .datum import dot, unit
                x = unit(basis['x'])
                radial = [dot([a-b for a,b in zip(tip,basis['origin_mm'])],x) for tip in tips]
                if not radial[0] < 0 < radial[1]:
                    raise InputSelectionError(name,'连续半圈两端须分别位于 12 点与 6 点方向')
                start = int(name == 'six')
            elif abs(distances[0]-distances[1]) <= .001 or max(distances)<=.001:
                raise InputSelectionError(name,'无法区分跨面端与 9 点侧保留端，自动识别未通过')
            else:
                start = int(distances[1] < distances[0])
            spec['extension']['boundary_end'] = start
            cuts[0].update(reverse=bool(start),orientation=-1 if start else 1)
        plan[name] = dict(start_index=start, tip_distances_mm=distances,
                          retained_interval=list(_interval(cuts)))
    return plan


def prepare(step, values, state, inputs):
    if (step['id']=='section12_profile' and
            state['flow'].get('design_policy',{}).get('section12_spec')=='V1.1-F14-1c'):
        from .section_pair_profiles import verify_f14, _specification
        verify_f14(_specification('12'))
        if values['width_mm'] != 13.:
            raise ValueError('已选 V1.1 图 1-c，12 点截宽必须为 13 mm')
    decision = trace(step,values,state)
    if requires_sources(state['flow']) and step['id'] in ('section9_profile','section12_profile','section6_profile'):
        from .section_pair_profiles import verify_template, _specification
        from .section_profile import specification9
        station = values.get('clock','9')
        verify_template(station, specification9() if station=='9' else _specification(station))
        decision['rim_template'] = dict(clock=station,source='L42–L44',width_mm=values['width_mm'])
    if step['operation'] in ('rim_finish','reference_baffle_assembly','reference_spoke_assembly'):
        sources = [s for s in state['flow'].get('steps',[]) if s['operation']=='native_symmetry']
        if sources:
            source, = sources
            record = state['outputs'][source['output']]
            measured = record['measurements']
            if not measured.get('reopened_verified'):
                raise ValueError('镜像前须核对本运行 02 保存重开结果')
            values = dict(values,mirror_basis={k: measured[k] for k in
                          ('point_mm','normal','pairs_mm','up_to_date')})
            decision['mirror_basis'] = dict(symmetry_sha256=record['sha256'],scope='two_pairs_and_column')
            if 'design_policy' in state['flow']:
                from .datum import unit,dot
                datum, = [s for s in state['flow']['steps'] if s['operation']=='native_datum']
                basis = state['outputs'][datum['output']]
                axes = basis['measurements']
                if not axes.get('reopened_verified') or not axes.get('local_basis'):
                    raise ValueError('镜像前须核对本运行 04 的局部轴向')
                if dot(unit(axes['y']),unit(measured['normal'])) < 0:
                    values['mirror_basis']['normal'] = [-v for v in measured['normal']]
                decision['mirror_basis']['axis_sha256'] = basis['sha256']
    if requires_sources(state['flow']) or 'design_policy' in state['flow']:
        if step['id']=='section_sources':
            record = inputs['source']
            observation = record['design_decision']['section_placement']['observation']
            values = dict(values,section_observation=observation)
            decision.update(profile9_sha256=record['sha256'])
        if step['id']=='section12_offsets':
            previous = next(s for s in state['flow']['steps'] if s['id']=='section9_profile')
            record = state['outputs'][previous['output']]
            placement = record['design_decision']['section_placement']
            if not record['measurements'].get('reopened_verified'):
                raise ValueError('12 点定向须先核对本运行的截面定位')
            origin,x,_,z = section_placement.frame_axes(placement['observation']['frame9'])
            target = dict(center_uv_mm=placement['targets_uv_mm']['12'],frame=origin+x+z,
                          placement_sha256=record['sha256'])
            values = dict(values,direction_target=target)
            decision['derived'].update(rule='sum_layers_center_trial',source='V42 + F13–16',
                                       direction_target=target,value_mm=None)
        if step['id']=='section9_offset':
            values = dict(values,observe_placement=True)
        if step['id'] in ('section9_profile','section12_profile','section6_profile'):
            clock = values.get('clock','9')
            source = next(s for s in state['flow']['steps'] if s['id']=='section9_offset')
            record = state['outputs'][source['output']]
            observation = record['measurements']['placement']
            trials = {**reference_values(state,step),**state.get('embedded_trials',{})}
            solution = section_placement.derive(observation,trials)
            origin,x,y,z = section_placement.frame_axes(observation['frame9'])
            frame = inputs['source']['measurements']['axis_data' if clock=='9' else 'frame']
            if not math.dist(frame,origin+(y if clock=='9' else x)+z)<1e-5:
                raise ValueError(clock+' 点草图原点或有向轴与设计基准不一致')
            values = dict(values,center_uv_mm=solution['targets_uv_mm'][clock])
            if clock=='12':
                from .section_sources import placement_binding
                curves = inputs['source']['measurements']['source_readback']
                endpoint = placement_binding({'Section12Source2':curves['Section12Source2'],
                                              'Section12Source3':curves['Section12Source3']},
                                             observation,clocks=('12',))['Section12Source2']
                values['reference_endpoint']=endpoint
                decision['reference_endpoint']=endpoint
            decision['section_placement'] = dict(solution,clock=clock,source_sha256=record['sha256'],
                                                 observation=observation)
            for key in section_placement.required(observation):
                decision.setdefault('bindings',{})[key] = dict(value=trials[key],unit='mm',
                    label=section_placement.TRIALS[key],origin='explicit_trial' if key in state.get('embedded_trials',{}) else 'reference_value',targets=['/center_uv_mm'])
    estimates = middle_estimates(state,step)
    if estimates:
        decision['middle_estimates'] = estimates
    if step['operation']=='reference_spoke_locators' and values.get('baffle',{}).get('wall_rule')=='half_baffle_thickness':
        limits = state.get('flow',{}).get('design_policy',{}).get('middle_limits_mm')
        guards = state['flow'].get('design_policy',{}).get('middle_guards_mm',{})
        if limits or guards:
            values = dict(values, middle_limits_mm={**guards,**limits})
            decision['middle_limits_mm'] = dict(limits)
            decision['middle_guards_mm'] = dict(guards)
            wheel=state['flow']['design_policy'].get('wheel_limits_mm')
            if wheel is not None:
                values['wheel_limits_mm']={k:wheel.get(k,1e-5) for k in ('A面','开关包络')}
                decision['wheel_limits_mm']=dict(wheel)
                if not wheel and not limits and state['flow']['design_policy'].get('engineering_trial'):
                    values['allow_contact_preview']=True
            priority = state['flow']['design_policy'].get('middle_priority')
            if priority:
                values['middle_priority']=decision['middle_priority']=priority
        h = state['parameters']['baffle_thickness_mm']
        if type(h) not in (float,int) or not math.isfinite(h) or h <= 0:
            raise ValueError('0078 辐板厚度无效')
        values = dict(values, baffle=dict(values['baffle'], expected_thickness_mm=h))
        decision['derived'] = dict(target='baffle_wall_pair_mm', source='0078',
            rule='half_baffle_thickness', operands_mm={'baffle_thickness_mm':h},
            value_mm=[h/2, h/2], basis_sha256=inputs['source']['sha256'])
    if _use_margin(state,step):
        from .datum import unit
        basis = inputs['source']['measurements']
        edges = values['guides']['nine']['edges']
        normal = unit(basis['y'])
        _,_,side = _nine_projection(dict(point_mm=basis['origin_mm'],normal=normal),edges,shared_contour(values['guides']))
        margin = state.get('embedded_trials',{}).get('guide_margin_mm')
        values['crossing_plan'] = dict(origin_mm=basis['origin_mm'],outward=[-side*v for v in normal],
                                       margin_mm=margin)
        for name in ('twelve','six'):
            values['guides'][name]['extension']['length_mm'] = None
        decision['bindings'].pop('guide_extension_mm')
        if margin is not None:
            decision['bindings']['guide_margin_mm'] = dict(value=margin,unit='mm',origin='explicit_trial',
            targets=['/crossing_plan/margin_mm'],label='引导线越界弧长余量')
        decision['basis_sha256'] = inputs['source']['sha256']
    edges = _search_edges(state, step)
    if edges:
        symmetry = inputs['source']
        guides = next(s['parameters']['guides'] for s in state['flow']['steps'] if s['operation']=='rim_guides')
        from .datum import unit
        rule = search_offset(symmetry['measurements'], edges, shared_contour(guides))
        outward = [rule['side']*v for v in unit(symmetry['measurements']['normal'])]
        values = dict(values, search_outward=outward)
        values.pop('reverse_offset',None)
        values.pop('extremum_type',None)
        decision['search_direction'] = dict(outward=outward, symmetry_sha256=symmetry['sha256'])
        spec = state['flow']['parameters']['reference_offset_mm']
        if ('freeze' not in spec and state['parameter_sources'].get('reference_offset_mm')
                not in ('explicit_trial','revision')):
            flow.validate_parameter('reference_offset_mm',spec,rule['value_mm'])
            values['offset_mm'] = rule['value_mm']
            decision['bindings']['reference_offset_mm'].update(value=rule['value_mm'],origin='geometry')
            decision['derived'] = dict(rule, symmetry_sha256=symmetry['sha256'])
        elif values['offset_mm'] <= rule['operands_mm']['max_projection']:
            from .inputs import InputSelectionError
            raise InputSelectionError('nine','指定辅助面未越过 9 点选边，请核对偏距和冻结条件。')
    elif step['operation']=='native_reference_distance' and 'design_policy' in state['flow']:
        from .inputs import InputSelectionError
        raise InputSelectionError('nine','辅助面需要本次 9 点选边与对称基准。')
    trials = state.get('embedded_trials',{})
    seeds = {**guide_seeds(state,step),**angle_seed(state,step,estimates)}
    fallback=reference_values(state,step)
    if trials or estimates or seeds or fallback:
        records=apply_embedded(step,values,{**fallback,**seeds,**_estimated_values(estimates),**trials})
        for key in records.keys() & fallback.keys() - trials.keys():
            records[key]['origin']='reference_value'
        for key in seeds.keys() - trials.keys():
            records[key]['origin']='angle_seed' if key=='middle_angle_deg' else 'guide_seed'
        if {'middle_position_u_mm','middle_position_v_mm'} <= estimates.keys() - trials.keys():
            values['search_middle_position'] = True
            values['middle_supports'] = [point for consumer in state['flow']['steps']
                if consumer['operation']=='reference_spoke_bridges'
                and consumer['inputs'].get('source')==step['output']
                for group in consumer['parameters']['groups'] for spline in group['splines']
                for point in spline['points'] if point['body']=='辐条中间段']
        for key in estimates.keys() - trials.keys():
            records[key]['origin']='estimated_trial'
        if records:
            decision.setdefault('bindings',{}).update(records)
    # 有基准输入的设计工序必须从该输入求站位。无上游的独立试验使用显式比例。
    if (step['operation']=='rim_guides' and 'design_policy' in state['flow']
            and 'source' in step['inputs']):
        basis = inputs.get('source',{}).get('measurements',{})
        from .datum import vector, unit, dot
        if not {'origin_mm','x','y'} <= basis.keys():
            raise ValueError('引导分段需要本次原点和设计 X、Y 方向')
        normal = unit(basis['x'])
        if abs(dot(normal,unit(basis['y']))) > 1e-7:
            raise ValueError('引导分段的设计 X、Y 方向不正交')
        values['trim_on_source'] = True
        decision['trim_plan'] = guide_trim_plan(basis,values['guides'])
        from .rim_guides import trim_topology
        y = unit(basis['y'])
        _,_,side = _nine_projection(dict(point_mm=basis['origin_mm'],normal=y), values['guides']['nine']['edges'],shared_contour(values['guides']))
        if basis.get('local_basis') and side != -1:
            from .inputs import InputSelectionError
            raise InputSelectionError('nine','9 点选边与本次局部负 Y 方向不一致')
        values['station_plan'] = {
            'toward_nine':[side*v for v in y], 'continuous_mm':trim_topology(values['guides']),
            'origin_mm':vector(basis['origin_mm']), 'normal':normal,
            'overrides':{k:trials[k] for k,*_ in embedded_fields(step) if k in trials}}
        if shared_contour(values['guides']):
            values['station_plan']['shared'] = True
        if 'nine_half_span_mm' in trials:
            span = trials['nine_half_span_mm']
            values['station_plan']['nine_half_span_mm'] = span
            decision['bindings']['nine_half_span_mm'] = dict(value=span,unit='mm',origin='explicit_trial',
                targets=['/station_plan/nine_half_span_mm'],label='连续半圈 9 点单侧试验跨度')
        decision['basis_sha256'] = inputs['source']['sha256']
    if step.get('id')=='switch_clearance' and state['flow'].get('design_policy',{}).get('wheel_limits_mm') is not None:
        locator=next(s for s in state['flow']['steps'] if s['id']=='spoke_locators')
        trial=state['outputs'][locator['output']]['measurements']['middle_search']
        values=dict(values,wheel_expected=trial['selected']['wheel'],wheel_limits_mm=trial['wheel_limits_mm'],
                    face_path=locator['parameters']['middle']['boundary']['surface_path'])
        if trial.get('contact_preview'):
            values['contact_preview']=True
        decision['wheel_expected']=trial['selected']['wheel']
    if step['operation']=='reference_baffle_assembly' and state['flow'].get('id')=='real-design-inputs-generated-armature':
        steps = {s['operation']:s for s in state['flow']['steps']}
        profile = state['outputs'][steps['reference_baffle_profile']['output']]
        before = profile['measurements']['width_mm']
        profile_spec=flow.resolve(steps['reference_baffle_profile']['parameters'],state['parameters'])
        if (type(before) not in (int,float) or not math.isfinite(before) or before<=0
                or not math.isclose(before,profile_spec['width_mm'],abs_tol=1e-6,rel_tol=0)):
            raise ValueError('辐板草图读回宽度与本轮设计不符')
        decision['baffle_recheck']={key:profile_spec[key] for key in
                                    ('upstream_bindings','thickness_mm','bottom_reserved_thickness_mm')}
        decision['baffle_width'] = dict(value_mm=before,profile_sha256=profile['sha256'])
    if step['operation']=='reference_spoke_locators' and state['flow'].get('id')=='real-design-inputs-generated-armature':
        width=inputs['source']['design_decision']['baffle_width']['value_mm']
        values = dict(values,baffle_width_mm=width)
    if step['operation']=='native_datum' and 'design_policy' in state['flow']:
        steps = {s['operation']:s for s in state['flow']['steps']}
        symmetry = state['outputs'][steps['native_symmetry']['output']]
        distance = inputs['source']
        edges = steps['rim_guides']['parameters']['guides']['nine']['edges']
        rule = origin_span(symmetry['measurements'],distance['measurements'],edges,
                           shared_contour(steps['rim_guides']['parameters']['guides']))
        decision['derived'] = dict(rule,symmetry_sha256=symmetry['sha256'],distance_sha256=distance['sha256'])
        values = dict(values,line_limits_mm=rule['value_mm'])
        from .datum import unit,vector
        from .inputs import InputSelectionError
        current = distance['measurements']
        if not current.get('reopened_verified') or not current.get('search_direction'):
            raise InputSelectionError('nine','缺少 03 重开的有向极值证据')
        outward = unit(current['search_direction']['outward'])
        side = math.copysign(1,rule['operands_mm']['signed_seed'])
        expected = [side*n for n in unit(symmetry['measurements']['normal'])]
        if math.dist(outward,expected)>1e-8:
            raise InputSelectionError('nine','极值方向与当前 9 点选区不符')
        values.pop('positive_z',None)
        values.update(positive_y=[-x for x in outward],
                      nine_seed_mm=vector(distance['measurements']['surface_point_mm']))
        decision['local_axis_rule']='negative_y_nine_positive_height'
    if step['operation']=='reference_spoke_locators' and values.get('middle_priority') and not values.get('search_middle_position'):
        raise ValueError('中间段位置已锁定或缺少当前几何估算依据，无法执行自动优化')
    return values,decision


def trace(step, values, state):
    """保存本次决定的数值与来源。显式提交与默认值相等时仍须区分。"""
    bindings = {}
    for key,path in flow._binding_paths(step['parameters']):
        if key not in flow.TRIAL_NAMES:
            continue
        if key not in bindings:
            spec = state['flow']['parameters'][key]
            bindings[key] = {'value':state['parameters'][key], 'unit':spec.get('unit',''),
                             'origin':state['parameter_sources'][key], 'targets':[]}
        bindings[key]['targets'].append(path)
    result = {'bindings':bindings} if bindings else {}
    op = step['operation']
    if op in ('reference_baffle_profile','reference_baffle_solid'):
        dims = baffle_dimensions(values)
        profile = op == 'reference_baffle_profile'
        target = 'neutral_offset_mm' if profile else 'half_thickness_mm'
        operands = {'thickness_mm':values['thickness_mm']}
        if profile:
            operands['bottom_reserved_thickness_mm'] = values['bottom_reserved_thickness_mm']
        result['derived'] = {'target':target, 'rule':'t+h/2' if profile else 'h/2',
                             'source':'0052' if profile else '0118', 'operands_mm':operands,
                             'value_mm':dims[target]}
    elif op == 'section_pair_offsets' and values.get('clock') == '12':
        layers = values['wrap_layers_mm']
        result['derived'] = {'target':'section12_offsets_mm', 'rule':'sum_layers_sample_signs',
                             'source':'H42/V42/W42', 'operands_mm':dict(layers),
                             'value_mm':wrap_offsets(layers)}
    elif op=='section_pair_offsets' and values.get('clock')=='6':
        from ai_cad.domain.steering_wheel.material_sections import stack
        recipe=stack('V44')
        result['section6_recipe']={**recipe,'actual_magnitudes_mm':[abs(v) for v in values['offsets_mm']],
                                   'direction_status':'C07_pending'}
    return result


def register_stations(decision, stations):
    """记录重开后的站位和实际分割比例，保留显式试验来源。"""
    for name, station in stations.items():
        plan = decision['trim_plan'][name]
        ratios = station['cut_ratios']
        if name == 'nine':
            plan['retained_interval'] = list(ratios)
        else:
            plan['retained_interval'] = [1-ratios[0],1.] if plan['start_index'] else [0.,ratios[0]]
        for i, value in enumerate(ratios,1):
            key = f'{name}_cut_{i}'
            if key not in station['overrides']:
                decision['bindings'][key].update(value=value,origin='geometry')
    decision['stations'] = stations


def current_records(state):
    for step in state['flow'].get('steps', []):
        record = state.get('outputs', {}).get(step['output'], {})
        if record.get('design_decision'):
            row = {'step':step['id'], 'sha256':record['sha256'], **record['design_decision']}
            if 'local_basis' in record.get('measurements',{}):
                row['local_basis'] = record['measurements']['local_basis']
            if 'search_direction' in record.get('measurements',{}):
                row['direction_readback'] = record['measurements']['search_direction']
            if 'wheel_readback' in record.get('measurements',{}):
                row['wheel_readback']=record['measurements']['wheel_readback']
            if 'middle_search' in record.get('measurements',{}):
                row['middle_search'] = record['measurements']['middle_search']
            for field in ('reopened_extents_mm','reopened_join_mm','sketch_roles'):
                if field in record.get('measurements',{}):
                    row[field] = record['measurements'][field]
            if 'locator_height_mm' in record.get('measurements',{}):
                row['locator_height_mm']=record['measurements']['locator_height_mm']
            if 'reopened_locator_walls_mm' in record.get('measurements',{}):
                row['wall_readback'] = record['measurements']['reopened_locator_walls_mm']
            if 'trim_plan' in row:
                measured = record['measurements']
                if measured.get('reopened_verified'):
                    row['trim_readback'] = {name:{key:guide[key] for key in
                        ('extended_length_mm','trimmed_length_mm','retained_interval','raw_length_mm','trim_reference') if key in guide}
                        for name,guide in measured['guides'].items()}
            yield row
