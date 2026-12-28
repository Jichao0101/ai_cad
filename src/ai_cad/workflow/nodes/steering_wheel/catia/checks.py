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
    return dict(version='2.0.0.dev0', status=state.get('status'), steps=records,
                failed_trial=latest.get('wheel_progress') if state.get('status')=='execution_error' else None,
                instructions=state.get('instructions', []), recovery=state.get('recovery'),
                changes=[e for e in state.get('events',[]) if e.get('event') in
                         ('parameter_retry','technical_retry','explicit_trial','confirmed')],
                parameters=state.get('parameters',{}), origins=state.get('parameter_sources',{}),
                inputs={k:dict(file=PureWindowsPath(v.get('file') or v.get('path') or '').name,
                               sha256=v.get('sha256'),unit=v.get('unit')) for k,v in
                        definition.get('external_objects',{}).items()},
                roles=definition.get('input_roles',{}), issues=state.get('input_issues',[]))


def engineering_report(state):
    """逐项披露登记工程检查的缺口；技术检查、样件尺寸不提升为DS通过。"""
    identities = state.get('flow', {}).get('engineering_checks', [])
    if not identities:
        return None
    from .resources import data
    catalog = data("ai_cad.domain.steering_wheel", "checks.json")
    entries = {item['id']: item for item in catalog['engineering_checks']}
    if not isinstance(identities, list) or len(set(identities)) != len(identities) or set(identities)-set(entries):
        raise ValueError('Unknown or duplicate engineering check')
    design=state.get('parameters') if 'design_policy' in state['flow'] else None
    results = []
    # 定位体阶段会在副本中调整圆角并重建拔模。早期结果保留在阶段报告中。
    changed = [s for s in state['flow'].get('steps',[]) if s.get('operation')=='reference_spoke_locators'
               and s['output'] in state.get('outputs',{})
               and 'baffle_recheck' in state['outputs'].get(s.get('inputs',{}).get('source'),{}).get('design_decision',{})]
    baffle_operation = 'reference_spoke_locators' if changed else 'reference_baffle_solid'
    for identity in identities:
        item = entries[identity]
        # 当前尚无已批准的业务测量/判据组合；不能从技术checks推定结果。
        if item['implementation_status'] != 'not_implemented':
            raise ValueError('Engineering check requires an implemented measurement evaluator')
        result = {**item, 'status': 'not_implemented', 'actual': None}
        if identity == 'Q03':
            result['planar_evidence'] = []
            for step in state['flow'].get('steps', []):
                if step.get('operation') != baffle_operation:
                    continue
                output = state.get('outputs', {}).get(step['output'], {})
                observation = output.get('measurements', {}).get('q03_planar_observation')
                if observation and output.get('sha256') and output.get('file'):
                    result['planar_evidence'].append({'step': step['id'], 'file': output['file'],
                        'sha256': output['sha256'], 'observation': observation})
        if identity in ('Q04', 'Q06'):
            evidence = []
            operation, measurement_key = {
                'Q04': ('section_pair_offsets', 'q04_measurement'),
                'Q06': (baffle_operation, 'q06_measurement')}[identity]
            for step in state['flow'].get('steps', []):
                if step['operation'] != operation: continue
                output = state.get('outputs', {}).get(step['output'])
                if output is None: continue
                measurement = output.get('measurements', {}).get(measurement_key)
                if measurement is not None:
                    evidence.append({'step': step['id'], 'file': output['file'], 'sha256': output['sha256'],
                                     'measurement': measurement})
                    if identity == 'Q04':
                        evidence[-1]['reopened_verified'] = output['measurements'].get('reopened_verified') is True
            result['measurement_evidence'] = evidence
            result['measurement_status'] = 'not_executed' if not evidence else (
                'measured' if all(e['measurement']['status']=='measured' for e in evidence) else 'not_executed')
        if identity == 'Q05':
            result['offset_evidence'] = []
            for step in state['flow'].get('steps', []):
                if step['operation'] != 'section_pair_offsets' or step.get('parameters', {}).get('clock') != '6':
                    continue
                output = state.get('outputs', {}).get(step['output'])
                if not output:
                    continue
                curves = output.get('measurements', {}).get('curves', [])
                by_source = {row.get('source'): row.get('readback_offset_mm') for row in curves}
                ordered = [by_source.get(f'Section6Source{i}') for i in range(1, 6)]
                valid = len(curves) == 5 and all(type(x) in (int, float) and math.isfinite(x) and x != 0
                                                 for x in ordered)
                result['offset_evidence'].append({
                    'step': step['id'], 'file': output['file'], 'sha256': output['sha256'],
                    'status': 'measured' if valid else 'not_executed',
                    'reopened_verified': output['measurements'].get('reopened_verified') is True,
                    'signed_offsets_mm': ordered if valid else None})
        if identity in ('Q04', 'Q05'):
            result['final_profile_evidence'] = []
            for step in state['flow'].get('steps', []):
                if step['operation'] != 'section_pair_profiles':
                    continue
                output = state.get('outputs', {}).get(step['output'], {})
                measured_profile = output.get('measurements', {}).get(identity.lower() + '_profile_measurement')
                if measured_profile is not None:
                    result['final_profile_evidence'].append({'step': step['id'], 'file': output['file'],
                        'sha256': output['sha256'], 'measurement': measured_profile})
        if identity == 'Q04':
            result['rule_results'] = []
            measured = evidence[0]['measurement'] if len(evidence) == 1 else {}
            targets = (_Q04_TARGETS_MM if design is None else
                       offset_targets(design,measured) if measured.get('direction_search') else [None]*5)
            for i, target in enumerate(targets):
                actual = _signed_offset(measured, i)
                rule = {'id': _Q04_RULES[i]['id'], 'name': f'12点偏置{i+1}', 'source_cells': 'H42,W42',
                        'target_mm': target, 'actual_mm': None, 'deviation_mm': None,
                        'numerical_tolerance_mm': _Q04_TOLERANCE_MM, 'status': 'not_executed',
                        'scope': 'native signed offset parameter; not final profile clearance'}
                if design is not None:
                    rule.update(source_cells='本轮材料叠层及几何定向',reference_mm=_Q04_TARGETS_MM[i])
                if target is not None and type(actual) in (int, float) and math.isfinite(actual):
                    rule.update(actual_mm=actual, deviation_mm=actual-target,
                                status='passed' if target-_Q04_TOLERANCE_MM<=actual<=target+_Q04_TOLERANCE_MM else 'failed')
                result['rule_results'].append(rule)
        if identity == 'Q06':
            # 设计一致性和知识树参考尺寸分开记录。
            rule = {'id': 'Q06.baffle_thickness', 'name': '辐板端面厚度', 'source_cells': 'V45',
                    'target_mm': _Q06_TARGET_MM, 'actual_mm': None, 'deviation_mm': None,
                    'numerical_tolerance_mm': _Q06_NUMERICAL_TOLERANCE_MM, 'status': 'not_executed',
                    'scope': 'parallel cap separation only; not foam thickness or regional minimum wall'}
            if design is not None:
                rule.update(source_cells='本轮辐板厚度',target_mm=design['baffle_thickness_mm'],reference_mm=_Q06_TARGET_MM)
            if len(evidence) == 1:
                measurement = evidence[0]['measurement']
                try:
                    actual = _cap_separation(measurement, require_construction=True)
                except ValueError as error:
                    actual = None
                    result['measurement_issue'] = str(error)
                if actual is not None:
                    deviation = actual - rule['target_mm']
                    rule.update(actual_mm=actual, deviation_mm=deviation,
                                status='passed' if rule['target_mm']-_Q06_NUMERICAL_TOLERANCE_MM<=actual<=rule['target_mm']+_Q06_NUMERICAL_TOLERANCE_MM else 'failed')
            result['rule_results'] = [rule]
            if len(evidence)==1 and measurement.get('status')=='measured':
                result['construction_readback'] = {k:measurement[k] for k in (
                    'neutral_to_base_mm','expected_neutral_offset_mm','cap_offsets_from_neutral_mm',
                    'source','reference_direction','base_axis_offset_mm','bottom_reserve_mm','expected_bottom_reserve_mm',
                    'technical_consistency') if k in measurement}
        rules = result.get('rule_results', [])
        if rules:
            executed = [r for r in rules if r['status'] != 'not_executed']
            result['coverage'] = 'partial' if executed else 'none'
            result['status'] = 'failed' if any(r['status']=='failed' for r in executed) else (
                'partial' if executed else 'not_executed')
            if not executed:
                if not evidence:
                    result['next_action'] = ('等待本次运行生成 12 点偏置并读回参数。' if identity == 'Q04'
                                             else '等待本次运行生成辐板实体并读回厚度。')
                else:
                    result['next_action'] = result.get('measurement_issue',
                        '请核对本次测量记录是否唯一、数值是否有效，修复后重新测量。')
        if changed and identity in ('Q03','Q06'):
            result['evaluation_stage']='post_interface'
            if identity=='Q06':
                result['rule_results'][0]['name']='接口调整后辐板端面厚度'
                if result['status']=='not_executed':
                    result['next_action']='接口调整后需在定位体副本重测辐板端面，原阶段读数仅供回查。'
        results.append(result)
    rules = [rule for group in results for rule in group.get('rule_results', [])]
    rule_counts = {status:sum(rule['status']==status for rule in rules)
                   for status in ('passed','failed','not_executed')}
    group_counts = {status:sum(group['status']==status for group in results)
                    for status in ('passed','failed','partial','not_executed','not_implemented')}
    from .clearance import RIM_STAGES, rim_observations
    observations = []
    for step in state['flow'].get('steps', []):
        if step.get('operation') in RIM_STAGES:
            observations.extend(rim_observations(step,state.get('outputs',{}).get(step['output'],{})))
        if step.get('operation') in ('section_profile','section_pair_profiles','rim_end_sections'):
            record = state.get('outputs', {}).get(step['output'], {})
            observations.extend(_section_observations(step, record))
        if step.get('operation')=='reference_spoke_locators':
            from .clearance import middle_observations
            observations.extend(middle_observations(step,state.get('outputs',{}).get(step['output'],{})))
        if step.get('id') != 'switch_clearance':
            continue
        record = state.get('outputs',{}).get(step['output'],{})
        from .clearance import switch_observation
        observation = switch_observation(record.get('measurements',{}))
        if observation:
            observations.append({'step':step['id'],'sha256':record['sha256'],**observation})
    from ai_cad.domain.steering_wheel.input_bindings import selection_evidence
    from .design_parameters import current_records
    from ai_cad.domain.steering_wheel.material_sections import audit
    definition = state['flow']
    tree = audit(results, cover_foam_mm=definition.get('design_policy',{}).get('cover_foam_mm'))
    return {'review':review_details(state), 'design_scope':design_scope(state), 'tree_audit':tree, **selection_evidence(state['flow'].get('input_snapshot')), 'kind': 'engineering_checks', 'run_id': state['run_id'], 'revision': state['revision'],
            'scope': 'registered knowledge-tree checks only; not full DS/Checklist coverage',
            'scope_gaps': state['flow'].get('scope_gaps', []),
            'source': catalog['source'], 'results': results, 'ds_status': 'not_evaluated',
            'total': len(results), **group_counts, 'pass_rate': None,
            'design_decisions': list(current_records(state)),
            'pending_parameter': state.get('pending_parameter'),
            'rule_counts': rule_counts, 'observations': observations, 'attempt_budget': state.get('attempt_budget')}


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
