"""验证固定检查规则并逐项判定；规则来源不等同于DS适用性批准。"""
import math


_Q06_TARGET_MM = 8.4
_Q06_NUMERICAL_TOLERANCE_MM = 1e-6
_Q06_RULE = {'id': 'Q06.baffle_thickness', 'measurement': 'q06_cap_separation_mm',
             'minimum': _Q06_TARGET_MM-_Q06_NUMERICAL_TOLERANCE_MM,
             'maximum': _Q06_TARGET_MM+_Q06_NUMERICAL_TOLERANCE_MM,
             'unit': 'mm', 'source': '知识树骨架建模知识树V45辐板8.4 mm；1e-6仅为数值比较容差',
             'version': 'knowledge-tree-1124-V45'}


_Q04_TARGETS_MM = [-6.2, -6.2, -6.2, -6.2, 6.2]
_Q04_TOLERANCE_MM = 1e-9  # 沿用内部偏置读回比较1e-12 m，不是业务放差。
_Q04_RULES = [{'id': f'Q04.offset_{i+1}', 'measurement': f'q04_offset_{i+1}_mm',
               'minimum': value-_Q04_TOLERANCE_MM, 'maximum': value+_Q04_TOLERANCE_MM,
               'unit': 'mm', 'source': '知识树H42/W42五条带符号偏置；1e-9 mm为数值读回容差',
               'version': 'knowledge-tree-1124-W42'} for i,value in enumerate(_Q04_TARGETS_MM)]


def baffle_check_facts(row):
    if all(row.get(k) == _Q06_RULE[k] for k in ('id', 'version', 'minimum', 'maximum')):
        return dict(id=row['id'], source_cells='V45', actual_mm=row.get('actual'),
                    target_mm=_Q06_TARGET_MM, status='passed' if row.get('passed') else 'failed')
    return {}


def offset_targets(parameters, measurement):
    layers=[parameters[f'section12_{key}_mm'] for key in ('leather','mat','foam')]
    signs=measurement['direction_search']['selected_signs']
    if len(signs)!=5 or any(type(v) not in (int,float) or v not in (-1,1) for v in signs):
        raise ValueError('12 点偏置方向证据无效')
    return [sign*sum(layers) for sign in signs]


def _signed_offset(measurement, index):
    values = measurement.get('signed_offsets_mm')
    if isinstance(values, list) and len(values) == len(_Q04_RULES):
        return values[index]


def _cap_separation(measurement, require_construction):
    if require_construction and measurement.get('technical_consistency') is not True:
        raise ValueError('辐板轴系基面、底部预留、端面厚度、中性面偏置或双向半厚读回不一致或缺失，请核对构造')
    value = measurement.get('cap_separation_mm')
    if (measurement.get('status') == 'measured' and type(value) in (int, float)
            and math.isfinite(value) and value > 0):
        return value


def _within_limits(rule, actual):
    return (('minimum' not in rule or actual >= rule['minimum'])
            and ('maximum' not in rule or actual <= rule['maximum']))


def _section_observations(step, record):
    """轮圈工序观察独立于 Q02 辐条截面积。"""
    measured = record.get('measurements', {})
    if not record.get('sha256') or not record.get('file'):
        return
    if measured.get('reopened_verified') and step.get('operation') in ('section_profile','section_pair_profiles'):
        clock = '9' if step['operation']=='section_profile' else step['parameters']['clock']
        for field, label in [('width_mm','宽度'),('reference_distance_mm','参考距离')]:
            value = measured.get(field)
            if type(value) in (int,float) and math.isfinite(value):
                yield {'step':step['id'],'group':'rim_process','name':clock+' 点轮圈草图'+label,
                       'actual_mm':value,'file':record['file'],'sha256':record['sha256'],
                       'status':'observed','reason':('保存重开实测，与驱动宽度核对。' if field=='width_mm'
                           else '保存重开后读取参考约束，仅供工序复核。')}
    if step.get('operation') == 'section_profile' and step['id'] == 'section9_profile':
        if type(measured.get('profile_geometry_valid')) is not int or measured['profile_geometry_valid'] != 1:
            return
        sections = [('9 点轮圈草图闭合轮廓', measured)]
    elif step.get('operation') == 'rim_end_sections':
        ends = measured.get('end_sections', {})
        sections = [('9 点轮圈起始端面', ends.get('Rim9_start', {})),
                    ('9 点轮圈终止端面', ends.get('Rim9_end', {}))]
    else:
        return
    for name, section in sections:
        area = section.get('area_mm2')
        if (type(area) in (int, float) and math.isfinite(area) and area > 0
                and section.get('up_to_date') in (1, True)):
            yield {'step': step['id'], 'group': 'rim_process', 'name': name + '面积',
                   'actual_mm2': area, 'file': record['file'], 'sha256': record['sha256'],
                   'status': 'observed', 'reason': '仅供轮圈工序复核，Q02 辐条截面积另行检查。'}


def design_scope(state, through=None):
    """只从本次工序产物取证。客户平台规则缺失时，仅能确认样件路线。"""
    definition = state['flow']
    if definition.get('id') != 'real-design-inputs-generated-armature':
        return None
    outputs = state.get('outputs', {})
    scope = dict(mode='design_review', platform_selection='not_evaluated',
                 frozen_regions='not_evaluated', surface_symmetry='not_evaluated',
                 platform_mirror_approval='not_evaluated', mirror_side='negative_y',
                 parameter_locks={name: spec['freeze'] for name, spec in definition['parameters'].items()
                                  if 'freeze' in spec}, basis_checks={})
    scope['source_issues'] = [i for i in state.get('input_issues',[]) if i.get('category')=='design_source']
    for step in definition['steps']:
        record = outputs.get(step['output'], {})
        measured = record.get('measurements', {})
        op = step['operation']
        if op == 'design_inputs' and record:
            scope['input_sha256'] = record['sha256']
            scope['copied_roles'] = sorted(measured.get('geometry', {}))
        check = measured.get('symmetry_check')
        if check and check.get('scope') == 'two_pairs_and_column':
            scope['basis_checks'][step['id']] = dict(
                sha256=record['sha256'], maximum_pair_deviation_mm=check['maximum_pair_deviation_mm'],
                origin_plane_error_mm=check['origin_plane_error_mm'],
                pair_drift_mm=check['pair_drift_mm'], direction_error=check['direction_error'])
        if step['id'] == through:
            break
    return scope


def review_details(state):
    from pathlib import PureWindowsPath
    definition = state['flow']
    records = []
    for step in definition.get('steps', []):
        out = state.get('outputs', {}).get(step.get('output'))
        if not out:
            continue
        record = next((e for e in reversed(state.get('executions', []))
                       if e.get('file') == out.get('file') and e.get('step') == step['id']), {})
        records.append(dict(step=step['id'], file=out.get('file'), sha256=out.get('sha256'),
                            elapsed_s=record.get('elapsed_s'), trial=out.get('design_decision',{}).get('engineering_trial'),
                            parameters=record.get('parameters',{}), measurements=out.get('measurements',{})))
    latest=(state.get('executions') or [{}])[-1]
    return dict(version='0.5.15', status=state.get('status'), steps=records,
                failed_trial=latest.get('wheel_progress') if state.get('status')=='execution_error' else None,
                instructions=state.get('instructions', []), recovery=state.get('recovery'),
                changes=[e for e in state.get('events',[]) if e.get('event') in
                         ('parameter_retry','technical_retry','explicit_trial','confirmed')],
                parameters=state.get('parameters',{}), origins=state.get('parameter_sources',{}),
                inputs={k:dict(file=PureWindowsPath(v.get('file') or v.get('path') or '').name,
                               sha256=v.get('sha256'),unit=v.get('unit')) for k,v in
                        definition.get('external_objects',{}).items()},
                roles=definition.get('input_roles',{}), issues=state.get('input_issues',[]))


def rules_for(step):
    """只接受带来源、版本和单位的checks列表；旧工作流不可续跑。"""
    if 'check' in step:
        raise ValueError('Legacy check is unsupported; migrate to checks')
    rules=step.get('checks', [])
    if not isinstance(rules,list) or ('checks' in step and not rules):
        raise ValueError('checks must be a nonempty list')
    engineering=step.get('engineering_rules', [])
    if engineering not in ([], ['Q06.baffle_thickness'], ['Q04.signed_offsets']):
        raise ValueError('Unknown or duplicate executable engineering rule')
    rules=list(rules)+([dict(_Q06_RULE)] if engineering==['Q06.baffle_thickness'] else
                       [dict(rule) for rule in _Q04_RULES] if engineering else [])
    seen=set()
    for rule in rules:
        for field in ('id','measurement','source'):
            if not isinstance(rule.get(field),str) or not rule[field].strip():
                raise ValueError('Check requires '+field)
        if rule['id'] in seen:raise ValueError('Duplicate check ID: '+rule['id'])
        seen.add(rule['id'])
        for field in ('version','unit'):
            if not isinstance(rule.get(field),str) or not rule[field].strip():
                raise ValueError('Check requires '+field)
        bounds=[name for name in ('minimum','maximum') if name in rule]
        if not bounds:raise ValueError('Check requires a minimum or maximum')
        for name in bounds:
            value=rule[name]
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
                raise ValueError('Check requires finite '+name)
        if len(bounds)==2 and rule['minimum']>rule['maximum']:
            raise ValueError('Check minimum exceeds maximum')
    return rules


def profile_diagnosis(step, measured):
    """将截面内部已知失败映射为可共享的诊断，不转发任意异常内容。"""
    if step.get('operation') not in {'section_profile','section_pair_profiles','reference_baffle_profile'} or measured.get('profile_geometry_valid') != 0:
        return {}
    reasons = {'Self-intersecting section profile': ('self_intersection','截面存在非相邻边交叉'),
               'Degenerate polygon edge': ('degenerate_edge','截面存在退化边'),
               'Degenerate polygon area': ('degenerate_area','截面面积退化')}
    reason = reasons.get(measured.get('profile_geometry_reason'))
    return ({'code':reason[0], 'reason':reason[1], 'scope':'technical_profile_validity_not_DS'} if reason else {})


def evaluate(step,measured,design=None):
    """缺项或非有限测量属于技术异常，不可作为设计改参依据。"""
    results=[]
    rules=rules_for(step)
    if (step.get('operation')=='reference_spoke_locators' and 'reopened_baffle_width_mm' in measured
            and measured.get('q06_measurement',{}).get('status')=='measured'):
        rules.append(dict(_Q06_RULE))
    for rule in rules:
        if rule['id'] in {r['id'] for r in _Q04_RULES}:
            index=next(i for i,r in enumerate(_Q04_RULES) if r['id']==rule['id'])
            actual=_signed_offset(measured.get('q04_measurement', {}), index)
        elif rule['id'] == _Q06_RULE['id']:
            evidence=measured.get('q06_measurement', {})
            actual=_cap_separation(evidence, step.get('operation') in ('reference_baffle_solid','reference_spoke_locators'))
        else:
            actual=measured.get(rule['measurement'])
        if isinstance(actual,bool) or not isinstance(actual,(int,float)) or not math.isfinite(actual):
            raise ValueError('Missing or invalid measurement: '+rule['measurement'])
        if design is not None and rule['id'] in {r['id'] for r in [*_Q04_RULES,_Q06_RULE]}:
            if rule['id']==_Q06_RULE['id']:
                target=design['baffle_thickness_mm']
                tolerance=_Q06_NUMERICAL_TOLERANCE_MM
            else:
                target=offset_targets(design,measured['q04_measurement'])[index]
                tolerance=_Q04_TOLERANCE_MM
            rule=dict(rule,minimum=target-tolerance,maximum=target+tolerance,
                      source='本轮设计尺寸与保存读回一致性，非 DS 放行',version='design-readback-1')
        passed=_within_limits(rule, actual)
        result = {**rule,'actual':actual,'passed':passed}
        if not passed and rule['measurement']=='profile_geometry_valid':
            result.update(profile_diagnosis(step, measured))
        results.append(result)
    return results
