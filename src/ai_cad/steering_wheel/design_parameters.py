"""工序前的确定性推导。仅使用已登记的计算，不读取文件或操作 CATIA。"""
import math

from . import flow


def baffle_dimensions(spec):
    if 'plane_offset_mm' in spec:
        raise ValueError('Neutral offset is derived; plane_offset_mm is unsupported')
    h = spec['thickness_mm']
    t = spec['bottom_reserved_thickness_mm']
    if (any(type(v) not in (int, float) or not math.isfinite(v) for v in (h,t))
            or h <= 0 or t < 0 or not math.isfinite(t+h/2)):
        raise ValueError('Baffle thickness must be positive and bottom reserve nonnegative finite mm')
    return {'neutral_offset_mm': t+h/2, 'half_thickness_mm': h/2}


def wrap_offsets(layers):
    if (not isinstance(layers, dict) or set(layers) != {'leather', 'mat', 'foam'}
            or any(type(v) not in (int,float) or not math.isfinite(v) or v < 0 for v in layers.values())):
        raise ValueError('Wrap layers require three nonnegative finite thicknesses in mm')
    total = sum(layers[key] for key in ('leather','mat','foam'))
    if not math.isfinite(total) or total <= 0:
        raise ValueError('Wrap total must be positive finite mm')
    # 知识树 H42/W42 的样件方向，不能推广为任意输入的向内法向。
    return [-total, -total, -total, -total, total]


def configure_design(registered, definition, basis):
    """由提案服务提供已经核对的本次试验依据。路径搬迁不改变样件身份。"""
    def identity(spec):
        assets = spec['external_objects']
        return {name: (assets[r['asset']]['sha256'], assets[r['asset']]['objects'][r['binding']],
                       assets[r['asset']]['coordinate_system'], assets[r['asset']]['unit'])
                for name,r in spec['input_roles'].items()}
    if registered.get('id') != 'real-design-inputs-generated-armature':
        return
    for step in definition['steps']:
        if step['operation']=='rim_guides':
            for name in ('twelve','six'):
                for suffix in ('_crossing_mm','_retained_mm'):
                    field=name+suffix
                    step.setdefault('checks',[]).append({
                        'id':'guide_'+field,'measurement':field,'minimum':1e-5,'unit':'mm',
                        'source':'0039–0044 保留段两端跨越对称面，1e-5 仅为数值容差','version':'1'})
    definition['design_policy'] = {
        'new_input': identity(registered) != identity(definition)
                     or any(a['parameters'] != b['parameters'] for a,b in
                            zip(registered['steps'], definition['steps']) if a['operation'] != 'design_inputs'),
        'explicit_trials': dict(basis),
    }


def initial_sources(definition, submitted, values):
    sources = {n:'submitted' if n in submitted else 'default' for n in values}
    policy = definition.get('design_policy', {})
    for key, row in policy.get('explicit_trials', {}).items():
        if (key not in flow.TRIAL_NAMES or row.get('basis') != 'explicit_trial'
                or row.get('unit') != definition['parameters'][key]['unit'] or row['value'] != values[key]):
            raise ValueError('试验参数与本次提案依据不符')
        sources[key] = 'explicit_trial'
    return sources


def missing_trial(state, step):
    definition = state['flow']
    if not definition.get('design_policy', {}).get('new_input'):
        return None
    for key,_ in flow._binding_paths(step['parameters']):
        if key not in flow.TRIAL_NAMES or state['parameter_sources'][key] in ('explicit_trial','revision'):
            continue
        spec = definition['parameters'][key]
        return {'step':step['id'], 'parameter':key, 'label':flow.TRIAL_NAMES[key][0],
                'unit':spec['unit'], 'reason':'该输入缺少取值依据，样件数值仅供对照。'}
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
        index = parameters['guides'][name]['extension']['boundary_end']
        samples = guides[name]['samples_mm']
        ends = [sign*signed(samples[:3]),sign*signed(samples[6:])]
        if not all(math.isfinite(v) for v in ends):
            raise ValueError('无效的引导线端点')
        result[name+'_crossing_mm'] = -ends[index]
        result[name+'_retained_mm'] = ends[1-index]
    return result


def origin_span(symmetry, distance, edges):
    """用 9 点选区确定半空间。以种子为中心的对称线限不依赖 CATIA 法向符号。"""
    from .datum import dot, unit, vector
    from .inputs import InputSelectionError
    p = vector(symmetry['point_mm'])
    n = unit(symmetry['normal'])
    def signed(point):
        return dot([x-y for x,y in zip(vector(point),p)],n)
    samples = [signed(e['samples_mm'][i:i+3]) for e in edges for i in (0,3,6)]
    tol = 1e-5
    if not samples or min(samples) <= tol and max(samples) >= -tol:
        raise InputSelectionError('nine','9 点引导边未唯一确定对称面的一侧，请复核选区。')
    side = 1 if min(samples)>0 else -1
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


def prepare(step, values, state, inputs):
    decision = trace(step,values,state)
    if step['operation']=='reference_baffle_assembly' and state['flow'].get('id')=='real-design-inputs-generated-armature':
        steps = {s['operation']:s for s in state['flow']['steps']}
        profile = state['outputs'][steps['reference_baffle_profile']['output']]
        before = profile['measurements']['width_mm']
        after = steps['reference_spoke_locators']['parameters']['baffle_width_mm']
        if not all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (before,after)):
            raise ValueError('辐板宽度依据缺失')
        if abs(before-after)>1e-6:
            if not step.get('requires_confirmation'):
                raise ValueError('辐板宽度变化需要阶段确认')
            decision['width_change'] = {'before_mm':before,'after_mm':after,
                                        'source':'0053 / 样件辐条定位工序','profile_sha256':profile['sha256']}
    if step['operation']=='native_datum' and state['flow'].get('design_policy'):
        steps = {s['operation']:s for s in state['flow']['steps']}
        symmetry = state['outputs'][steps['native_symmetry']['output']]
        distance = inputs['source']
        edges = steps['rim_guides']['parameters']['guides']['nine']['edges']
        rule = origin_span(symmetry['measurements'],distance['measurements'],edges)
        decision['derived'] = dict(rule,symmetry_sha256=symmetry['sha256'],distance_sha256=distance['sha256'])
        values = dict(values,line_limits_mm=rule['value_mm'])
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
    return result


def current_records(state):
    for step in state['flow'].get('steps', []):
        record = state.get('outputs', {}).get(step['output'], {})
        if record.get('design_decision'):
            yield {'step':step['id'], 'sha256':record['sha256'], **record['design_decision']}
