"""方向盘流程依赖与参数绑定；不调用模型或CAD，不推断快照恢复已完成。"""
from copy import deepcopy
import math


# 四条登记流程共用的试验参数名称，由 describe 发布给模型和参数清单。
TRIAL_NAMES = {
    'reference_offset_mm': ('基准偏置', '基准偏置距离'),
    'guide_extension_mm': ('引导线外推长度', '轮圈引导线外推长度'),
    'section9_offset_mm': ('9点截面偏置', '9点截交线偏置'),
    'section9_width_mm': ('9点截面宽度', '9点轮圈截面宽度'),
    'section12_width_mm': ('12点截面宽度', '12点轮圈截面宽度'),
    'section6_width_mm': ('6点截面宽度', '6点轮圈截面宽度'),
    'draft_second_angle_deg': ('辐板第二侧拔模角', '第二侧拔模角', '第二侧拔模角度'),
    'first_spline_start_tension': ('第一条样条线首端张力', '首条样条起点张力', '样条线1首端张力'),
    'baffle_width_mm': ('辐板宽度','辐板宽'),
    'baffle_thickness_mm': ('辐板厚度', '辐板厚'),
    'section12_leather_mm': ('12点皮革厚度', '12点皮层厚度'),
    'section12_mat_mm': ('12点垫层厚度',),
    'section12_foam_mm': ('12点发泡厚度', '12点发泡层厚度'),
}


class ParameterPolicyError(ValueError):
    """登记的业务边界或冻结约定不允许当前取值。"""

    def __init__(self, message, **policy):
        super().__init__(message)
        self.policy = policy


def parameter_limits(name, spec):
    """核对登记依据，返回技术范围与批准范围的交集。缺少批准范围时只沿用技术边界。"""
    limits = {k: spec[k] for k in ('min', 'max') if k in spec}
    status = spec.get('business_range_status', 'not_provided')
    def finite(x):
        return type(x) in (int, float) and math.isfinite(x)
    def sourced(row, fields):
        return (isinstance(row, dict) and set(row) == fields and
                isinstance(row['source'], str) and row['source'].strip())
    if not all(finite(v) for v in limits.values()):
        raise ParameterPolicyError(f'{name} 技术范围无效')
    if status == 'approved':
        bounds = spec.get('business_range')
        if (not sourced(bounds, {'min', 'max', 'source'}) or
                not all(finite(bounds[k]) for k in ('min','max')) or
                not isinstance(spec.get('unit'), str) or not spec['unit'].strip()):
            raise ParameterPolicyError(f'{name} 批准范围需要数值上下限、参数单位和依据')
        limits = {'min': max(bounds['min'], limits.get('min', -math.inf)),
                  'max': min(bounds['max'], limits.get('max', math.inf))}
    elif status != 'not_provided' or 'business_range' in spec:
        raise ParameterPolicyError(f'{name} 业务范围与批准状态不一致')
    if limits.get('min', -math.inf) > limits.get('max', math.inf):
        raise ParameterPolicyError(f'{name} 取值范围冲突')
    if (status == 'approved' or 'freeze' in spec) and 'default' in spec:
        value = spec['default']
        if not finite(value) or not limits.get('min', -math.inf) <= value <= limits.get('max', math.inf):
            raise ParameterPolicyError(f'{name} 登记默认值与有效范围冲突')
    if 'freeze' in spec:
        rule = spec['freeze']
        if (not sourced(rule, {'at','source'}) or rule['at'] not in ('default','start')
                or (rule['at'] == 'default' and not finite(spec.get('default')))):
            raise ParameterPolicyError(f'{name} 冻结条件或依据无效')
    return limits


def validate_parameter(name, spec, value, previous=None):
    limits = parameter_limits(name, spec)
    if type(value) not in (int,float) or not math.isfinite(value):
        raise ValueError('Parameter outside declared range: '+name)
    if not limits.get('min', -math.inf) <= value <= limits.get('max', math.inf):
        if spec.get('business_range_status') == 'approved':
            raise ParameterPolicyError(f"{name} 必须在技术和批准范围交集 {limits['min']} 至 {limits['max']} {spec['unit']} 内",
                                       parameter=name, limits=limits, unit=spec['unit'], constraint='approved_range')
        raise ParameterPolicyError('Parameter outside declared range: '+name, parameter=name,
                                   limits=limits, unit=spec.get('unit'), constraint='technical_range')
    freeze = spec.get('freeze')
    if freeze and (freeze['at'] == 'default' or previous is not None):
        locked = spec['default'] if freeze['at'] == 'default' else previous[name]
        if value != locked:
            raise ParameterPolicyError(f'{name} 已冻结为 {locked}，请保留原值',
                                       parameter=name, locked=locked, unit=spec.get('unit'), constraint='frozen')


def parameter_context(spec):
    """仅公开可用于提案的数值和冻结时点，审批原文及本机路径留在服务端。"""
    result = {k:spec[k] for k in ('min','max','unit','business_range_status') if k in spec}
    if 'trial_names' in spec:
        result['trial_names'] = list(spec['trial_names'])
    if 'business_range' in spec:
        result['business_range'] = {k:spec['business_range'][k] for k in ('min','max')}
    if 'freeze' in spec:
        result['freeze_at'] = spec['freeze']['at']
    return result


def effective_candidate(state, values, changes=()):
    # 一项余量会产生两条不同的外推长度，不能与样件共用的总长合并比较。
    span = state.get('embedded_trials',{}).get('nine_half_span_mm')
    if span is not None:
        values = dict(values, nine_half_span_mm=span)
    margin = state.get('embedded_trials',{}).get('guide_margin_mm')
    if (margin is None or 'guide_extension_mm' in changes
            or state.get('parameter_sources',{}).get('guide_extension_mm')=='revision'):
        return values
    result = dict(values,guide_margin_mm=margin)
    result.pop('guide_extension_mm',None)
    return result


def effective_attempts(state):
    """以前一轮尚无消费者的空位作补值比较，保留各次实际提交快照。"""
    rows=[dict(item) for item in state.get('attempts',[])]
    for event in state.get('events',[]):
        if event.get('event')=='parameter_retry' and event['parameter']=='nine_half_span_mm':
            for row in rows[event['attempt']-1:]:
                row['nine_half_span_mm']=event['value']
        elif event.get('event')=='geometry_parameter':
            rows[event['attempt']-1][event['parameter']]=event['value']
        elif event.get('event')=='explicit_trial' and not event.get('embedded'):
            for row in rows[:event['attempt']]:
                row[event['parameter']]=event['value']
    margin = state.get('embedded_trials',{}).get('guide_margin_mm')
    if margin is not None:
        first_total = next((e['attempt'] for e in state['events']
                            if e.get('event')=='parameter_retry' and e['parameter']=='guide_extension_mm'),
                           len(rows)+1)
        for row in rows[:first_total-1]:
            row.pop('guide_extension_mm',None)
            row['guide_margin_mm']=margin
    return rows


def attempt_budget(state):
    """同参重试和改参重跑共用运行上限。首次提交、补输入和确认均不扣重试次数。"""
    attempts = effective_attempts(state)
    maximum = state.get('flow', {}).get('max_attempts')
    if not attempts or type(maximum) is not int or not 1 <= maximum <= 4:
        return None
    limit = maximum - 1
    retries = len(attempts) - 1
    technical = sum(before == after for before, after in zip(attempts, attempts[1:]))
    return {'retry_limit': limit, 'technical_retries': technical,
            'parameter_retries': retries - technical, 'remaining': max(0, limit - retries)}


def expand_spoke_layouts(definition):
    """将明确配置的辐条布局展开为既有工序；不生成位置、尺寸或业务选型规则。"""
    result=deepcopy(definition)
    expanded=[]
    for step in result['steps']:
        if 'check' in step:
            raise ValueError('Legacy check is unsupported; migrate to checks')
        if step['operation']!='spoke_layout':
            expanded.append(step);continue
        config=step['parameters'];prefix=step['id']
        required={'side_mode','mirror_side','six_spoke_enabled','side_spokes'}
        if required-set(config) or set(config)-required-{'six_spoke'}:
            raise ValueError('Spoke layout requires side_mode, mirror_side, six_spoke_enabled and side_spokes')
        if config['side_mode'] not in ('single','double'):
            raise ValueError('side_mode must be single or double')
        if type(config['mirror_side']) is not bool or type(config['six_spoke_enabled']) is not bool:
            raise ValueError('Spoke layout switches must be explicit booleans, fixed before start')
        count=1 if config['side_mode']=='single' else 2
        if not isinstance(config['side_spokes'],list) or len(config['side_spokes'])!=count:
            raise ValueError('Provide one positioned side spoke for single mode or two for double mode')
        if config['six_spoke_enabled'] != ('six_spoke' in config):
            raise ValueError('Provide six_spoke geometry exactly when six_spoke_enabled is true')
        if 'basis' not in step['inputs']:
            raise ValueError('Spoke layout requires an explicit basis input')
        specifications=[('side_'+str(i+1),spec) for i,spec in enumerate(config['side_spokes'])]
        if config['six_spoke_enabled']:specifications.append(('six',config['six_spoke']))
        generated=[];outputs={}
        for role,spec in specifications:
            name=prefix+'_'+role
            branch=_spoke_geometry_steps(name,spec,step['inputs'])
            generated.extend(branch)
            output=branch[-1]['output']
            if role!='six' and config['mirror_side']:
                generated.append({'id':name+'_mirror','operation':'mirror',
                                  'inputs':{'source':output,'basis':step['inputs']['basis']},
                                  'output':name+'_mirrored_part','parameters':{}})
                output=name+'_mirrored_part'
            outputs[role]=output
        if len(outputs)>1:
            generated.append({'id':prefix,'operation':'combine',
                              'inputs':{**outputs,'basis':step['inputs']['basis']},
                              'output':step['output'],'parameters':{}})
        else:
            generated[-1]['id']=prefix;generated[-1]['output']=step['output']
        for key in ('checks','requires_confirmation'):
            if key in step:generated[-1][key]=deepcopy(step[key])
        expanded.extend(generated)
    result['steps']=expanded
    _share_boundary_checks(expanded)
    return result


def _share_boundary_checks(steps):
    """在轮圈选边时预检同一 A 面上的辐条边。只传冻结几何，不传文档引用。"""
    guides = [step for step in steps if step['operation']=='rim_guides']
    locators = [step for step in steps if step['operation']=='reference_spoke_locators']
    if len(guides) != 1 or len(locators) != 1:
        return
    guide = guides[0]['parameters']
    locator = locators[0]['parameters']
    boundaries = {'middle':locator['middle']['boundary'], 'baffle':locator['baffle']['boundary_sources']}
    if any(spec['surface_path'] != guide['surface_path'] for spec in boundaries.values()):
        raise ValueError('轮圈与辐条预检需要同一张 A 面')
    guide['boundary_checks'] = {key:deepcopy(spec['source_edge_bindings']) for key,spec in boundaries.items()}



def _spoke_geometry_steps(name,spec,inputs):
    """封装单根辐条的构造差异；返回普通阶段步骤，镜像与布局不需了解曲面细节。"""
    if not isinstance(spec,dict):raise ValueError('Spoke geometry must be an object: '+name)
    if spec.get('construction')=='surface_demo':
        if set(spec)-{'construction','parameters','cutting_tool','checks'} or not isinstance(spec.get('parameters'),dict):
            raise ValueError('Surface demo requires explicit parameters: '+name)
        steps=[{'id':name,'operation':'surface_spoke_demo','inputs':deepcopy(inputs),
                'output':name+'_part','parameters':spec['parameters']}]
        if 'checks' in spec:steps[0]['checks']=spec['checks']
        if 'cutting_tool' in spec:
            steps.append({'id':name+'_cut','operation':'subtract',
                          'inputs':{'stock':name+'_part','tool':spec['cutting_tool']},
                          'output':name+'_cut_part','parameters':{}})
        return steps
    if spec.get('construction')=='surface':
        required={'construction','source','locator_parts','parameters'}
        if required-set(spec) or set(spec)-required-{'cutting_tool'}:
            raise ValueError('Surface spoke requires source, locator_parts and parameters: '+name)
        locators=spec['locator_parts']
        if not isinstance(locators,dict) or set(locators)!={'1','2','3'}:
            raise ValueError('Explicit locator part assets 1, 2 and 3 are required: '+name)
        assets=[spec['source'],*locators.values()]
        if 'cutting_tool' in spec:assets.append(spec['cutting_tool'])
        if any(not isinstance(asset,str) or not asset for asset in assets):
            raise ValueError('Surface spoke assets must be nonempty object IDs: '+name)
        if (not isinstance(spec['parameters'],dict) or
                not isinstance(spec['parameters'].get('connections'),dict) or
                set(spec['parameters']['connections'])!={'4','5'}):
            raise ValueError('Complete surface spoke layout requires connection shells 4 and 5: '+name)
        steps=[{'id':name,'operation':'surface_spoke',
                'inputs':{**deepcopy(inputs),'source':spec['source']},
                'output':name+'_connections','parameters':spec['parameters']},
               {'id':name+'_assemble','operation':'combine',
                'inputs':{'connections':name+'_connections',
                          **{'locator_'+key:value for key,value in locators.items()},'basis':inputs['basis']},
                'output':name+'_part','parameters':{}}]
        if 'cutting_tool' in spec:
            steps.append({'id':name+'_cut','operation':'subtract',
                          'inputs':{'stock':name+'_part','tool':spec['cutting_tool']},
                          'output':name+'_cut_part','parameters':{}})
        return steps
    if set(spec)-{'sections','thickness_mm','guide_bends_mm'}:
        raise ValueError('Unsupported spoke geometry fields: '+name)
    if spec.get('thickness_mm') is None or not isinstance(spec.get('sections'),list) or len(spec['sections'])!=3:
        raise ValueError('Provide thickness_mm and three positioned sections: '+name)
    for section in spec['sections']:
        if not isinstance(section,dict) or set(section)!={'center_mm','x','y','width_mm'} or any(v is None for v in section.values()):
            raise ValueError('Each section requires center_mm, x, y and width_mm: '+name)
    return [{'id':name,'operation':'spoke','inputs':deepcopy(inputs),
             'output':name+'_part','parameters':spec}]


def parameter_names(value):
    if isinstance(value,dict):
        if set(value)=={'parameter'}:
            if not isinstance(value['parameter'],str):
                raise ValueError('Parameter binding must name a parameter')
            return {value['parameter']}
        return set().union(*(parameter_names(v) for v in value.values()))
    if isinstance(value,list):
        return set().union(*(parameter_names(v) for v in value))
    return set()


def resolve(value, parameters):
    if isinstance(value,dict):
        if set(value)=={'parameter'}:
            name=value['parameter']
            if name not in parameters:
                raise ValueError('Missing parameter: '+name)
            return deepcopy(parameters[name])
        return {key:resolve(item,parameters) for key,item in value.items()}
    if isinstance(value,list):
        return [resolve(item,parameters) for item in value]
    return value


def ordered_steps(flow):
    """外部对象和生产者显式声明；依赖循环或引用缺项在CAD执行前拒绝。"""
    steps=flow['steps']
    ids=set();producers={};external=set(flow.get('external_objects',[]))
    declared=set(flow['parameters'])
    for step in steps:
        if not isinstance(step['id'],str) or not step['id'] or step['id'] in ids:
            raise ValueError('Duplicate or empty step ID')
        ids.add(step['id'])
        output=step['output']
        if not isinstance(output,str) or not output or output in producers or output in external:
            raise ValueError('Duplicate or invalid output')
        producers[output]=step['id']
        unknown=parameter_names(step['parameters'])-declared
        if unknown:
            raise ValueError('Undeclared parameters: '+', '.join(sorted(unknown)))
        if not isinstance(step['inputs'],dict) or any(not isinstance(v,str) for v in step['inputs'].values()):
            raise ValueError('Inputs must map roles to object IDs')
        for role,object_id in step['inputs'].items():
            manifest=flow.get('external_objects',{})
            spec=manifest.get(object_id,{}) if isinstance(manifest,dict) else {}
            if spec.get('coordinate_system')=='part_local' and (step['operation']!='place' or role!='source'):
                raise ValueError('Local-coordinate asset must first enter place as source: '+object_id)
    missing={v for step in steps for v in step['inputs'].values()}-set(producers)-external
    if missing:
        raise ValueError('Missing objects: '+', '.join(sorted(missing)))
    pending=list(steps);available=set(external);ordered=[]
    while pending:
        ready=[s for s in pending if set(s['inputs'].values())<=available]
        if not ready:
            raise ValueError('Cyclic step dependencies')
        for step in ready:
            ordered.append(step);available.add(step['output']);pending.remove(step)
    return ordered


def rebuild_plan(flow, changed_parameters, completed, *, changed_steps=()):
    """仅计算实际失效分支；CAD执行器必须另行证明保留对象没有被快照回退删除。"""
    ordered=ordered_steps(flow)
    changed=set(changed_parameters);done=set(completed)
    if changed-set(flow['parameters']):
        raise ValueError('Unknown changed parameter')
    if done-{s['id'] for s in ordered}:
        raise ValueError('Unknown completed step')
    producers={s['output']:s['id'] for s in ordered}
    for step in ordered:
        if step['id'] in done and any(producers[v] not in done for v in step['inputs'].values() if v in producers):
            raise ValueError('Completed step has incomplete dependencies')
    if set(changed_steps)-{s['id'] for s in ordered}:
        raise ValueError('Unknown changed step')
    affected=set();outputs=set()
    for step in ordered:
        if step['id'] in changed_steps or parameter_names(step['parameters']) & changed or set(step['inputs'].values()) & outputs:
            affected.add(step['id']);outputs.add(step['output'])
    return {
        'invalidated':[s['id'] for s in ordered if s['id'] in affected & done],
        'retained':[s['id'] for s in ordered if s['id'] in done-affected],
        'execute':[s['id'] for s in ordered if s['id'] in affected or s['id'] not in done],
        'affected_outputs':[s['output'] for s in ordered if s['id'] in affected],
    }


def _binding_paths(value,path=''):
    """只列绑定所在字段的JSON Pointer，不展开固定几何或外部清单。"""
    if isinstance(value,dict):
        if set(value)=={'parameter'}:
            yield value['parameter'],path
        else:
            for key,item in value.items():
                escaped=str(key).replace('~','~0').replace('/','~1')
                yield from _binding_paths(item,path+'/'+escaped)
    elif isinstance(value,list):
        for index,item in enumerate(value):yield from _binding_paths(item,path+'/'+str(index))


def describe(definition):
    """给宿主的只读流程契约；影响范围复用执行器的同一个依赖算法。"""
    layouts={step['id']:{key:deepcopy(step['parameters'].get(key))
                        for key in ('side_mode','mirror_side','six_spoke_enabled')}
             for step in definition['steps'] if step['operation']=='spoke_layout'}
    definition=expand_spoke_layouts(definition)
    ordered=ordered_steps(definition);completed=[step['id'] for step in ordered]
    steps=[]
    for step in ordered:
        summary={key:deepcopy(step[key]) for key in ('id','operation','inputs','output','checks','requires_confirmation') if key in step}
        bindings={}
        for name,path in _binding_paths(step['parameters']):bindings.setdefault(name,[]).append(path)
        summary['parameter_bindings']=bindings
        steps.append(summary)
    effects={}
    for name in definition['parameters']:
        plan=rebuild_plan(definition,{name},completed)
        effects[name]={'direct_steps':[s['id'] for s in steps if name in s['parameter_bindings']],
                       'affected_steps':plan['invalidated'],'unaffected_steps':plan['retained']}
    parameters = deepcopy(definition['parameters'])
    for name, spec in parameters.items():
        if name in TRIAL_NAMES:
            spec['trial_names'] = list(TRIAL_NAMES[name])
    return {'fixture_only':definition.get('fixture_only',False),'spoke_layouts':layouts,'parameters':parameters,
            'scope_gaps':[{key:gap[key] for key in ('feature','subject','status','requirement') if key in gap}
                          for gap in definition.get('scope_gaps',[])],
            'max_attempts':definition['max_attempts'],'steps':steps,'parameter_effects':effects}
