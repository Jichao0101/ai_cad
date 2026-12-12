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
