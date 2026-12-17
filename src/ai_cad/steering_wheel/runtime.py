"""阶段资产执行器：参数变更按依赖失效，未变分支保留原文件。"""
import hashlib,json,re,uuid,traceback,math
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from ai_cad.publication import replace_metadata
from . import flow, checks, design_parameters, inputs as input_assets, cad_execution
from .cad_documents import observe_effects


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def execution_signature():
    """记录执行代码及固定JSON定义版本，供所有续跑入口校验。"""
    if getattr(sys, 'frozen', False):
        # 发布清单由构建器产生；不遍历冻结环境中不存在的源码，也不退回空签名。
        executable = Path(sys.executable).resolve(strict=True)
        root = executable.parent
        manifest = read(root / 'execution-manifest.json')
        files = manifest.get('files')
        if (manifest.get('schema_version') != 1 or not isinstance(files, dict)
                or executable.name not in files):
            raise ValueError('Frozen execution manifest must include the executable')
        for name, expected in files.items():
            relative = Path(name)
            if (relative.is_absolute() or relative.drive or '..' in relative.parts
                    or not isinstance(expected, str) or not re.fullmatch('[0-9a-f]{64}', expected)):
                raise ValueError('Invalid frozen execution manifest entry')
            path = (root / relative).resolve(strict=True)
            if not path.is_relative_to(root) or not path.is_file() or digest(path) != expected:
                raise ValueError('Frozen execution file missing or changed: ' + name)
        payload = {'mode': 'frozen', 'schema_version': 1, 'files': files}
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    package=Path(__file__).resolve().parents[1]
    paths=sorted(path for pattern in ('*.py','*.json') for path in package.rglob(pattern))
    files={str(path.relative_to(package)):digest(path) for path in paths}
    return hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()


def verify_versions(state):
    """所有续跑入口共用版本边界；代码或规则迁移不能隐式复用旧检查点。"""
    if state.get('execution_signature')!=execution_signature():
        raise ValueError('Execution code version changed or checkpoint lacks a code signature')
    if state.get('flow_signature')!=hashlib.sha256(json.dumps(state['flow'],sort_keys=True).encode()).hexdigest():
        raise ValueError('Flow version changed or checkpoint lacks a flow signature')
    for name, spec in state['flow']['parameters'].items():
        if 'freeze' in spec:
            flow.validate_parameter(name, spec, state['parameters'][name], state['attempts'][0])


def publish(folder,state):
    state['revision']+=1
    state['attempt_budget'] = flow.attempt_budget(state)
    engineering = checks.engineering_report(state)
    if engineering is not None:
        state['engineering_report'] = engineering
        state['ds_status'] = engineering['ds_status']
    temporary=folder/'state.tmp'
    temporary.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
    replace_metadata(temporary,folder/'state.json')


@contextmanager
def lock(folder):
    import msvcrt
    with (folder/'run.lock').open('a+b') as stream:
        if stream.tell()==0:stream.write(b'0');stream.flush()
        stream.seek(0)
        msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
        try:yield
        finally:
            stream.seek(0);msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)


def values_for(specs,changes,previous=None):
    result=dict(previous or {})
    if set(changes)-set(specs):raise ValueError('Unknown parameter')
    for name,spec in specs.items():
        value=changes.get(name,result.get(name,spec.get('default')))
        if value is None:raise ValueError('Missing parameter: '+name)
        flow.validate_parameter(name, spec, value, previous)
        result[name]=float(value)
    return result


def validated_values(definition, changes, previous=None):
    """在建任务或失效已有产物前，复用当前工序的纯参数校验。"""
    from . import (native_datum, reference_baffle, rim_guides, section_offset,
                   section_pair_offsets, section_pair_profiles, section_profile)
    values = values_for(definition['parameters'], changes, previous)
    if (definition.get('design_policy',{}).get('section12_spec')=='V1.1-F14-1c'
            and values.get('section12_width_mm')!=13.):
        raise flow.ParameterPolicyError('V1.1 图 1-c 的 12 点截宽为 13 mm')
    validators = {
        'native_reference_distance': native_datum.validate_reference_distance,
        'rim_guides': rim_guides.validate,
        'section_offset': section_offset.validate,
        'section_profile': section_profile.validate,
        'section_pair_offsets': section_pair_offsets.validate,
        'section_pair_profiles': section_pair_profiles.validate,
        'reference_baffle_profile': reference_baffle.validate_thickness,
    }
    for step in definition['steps']:
        validate = validators.get(step['operation'])
        if validate and flow.parameter_names(step['parameters']):
            try:
                validate(flow.resolve(step['parameters'], values))
            except ValueError as error:
                raise ValueError(step['id'] + ': ' + str(error)) from error
    return values


def check_step(folder,state,step,measured):
    results=checks.evaluate(step,measured)
    if not results:return True
    failed=[result for result in results if not result['passed']]
    state['check']={'step':step['id'],**(failed or results)[0],'results':results}
    payload={'run_id':state['run_id'],'step':step['id'],'output':state['outputs'][step['output']],
             'results':results,'passed':not failed,'ds_status':state['ds_status']}
    data=json.dumps(payload,ensure_ascii=False,sort_keys=True,indent=2).encode('utf-8')
    fingerprint=hashlib.sha256(data).hexdigest()
    name='checks-'+step['id']+'-'+fingerprint+'.json'
    (folder/name).write_bytes(data)
    record={'file':name,'sha256':fingerprint,'passed':not failed}
    reports=state.setdefault('check_reports',{})
    if reports.get(step['id'])!=record:
        state['events'].append({'event':'checks_evaluated','step':step['id'],'attempt':len(state['attempts']),**record})
    reports[step['id']]=record
    if failed:
        state['status']='check_failed';publish(folder,state);return False
    return True


def confirmation_report(state,step):
    """仅绑定本阶段参数与输入/输出版本，无关分支改参不使确认失效。"""
    actual=flow.resolve(step['parameters'],state['parameters'])
    derived=state['outputs'][step['output']].get('design_decision',{}).get('derived',{})
    if derived.get('target') in ('line_limits_mm','offset_mm'):
        actual[derived['target']]=derived['value_mm']
    basis = state['outputs'][step['output']]['measurements']
    if 'local_basis' in basis:
        actual.update(positive_y=basis['y'],positive_z=basis['z'])
    payload={'run_id':state['run_id'],'step':step,
             'parameters':actual,
             'parameter_specs':{name:state['flow']['parameters'][name] for name in sorted(flow.parameter_names(step['parameters']))},
             'inputs':{role:state['outputs'][name] for role,name in step['inputs'].items()},
             'output':state['outputs'][step['output']],
             'checks':checks.evaluate(step,state['outputs'][step['output']]['measurements']),
             'ds_status':state['ds_status']}
    scope = checks.design_scope(state,step['id'])
    if scope:
        payload['design_scope'] = scope
    return json.dumps(payload,ensure_ascii=False,sort_keys=True,indent=2).encode('utf-8')


def stage_gate(folder,state,step):
    if not check_step(folder,state,step,state['outputs'][step['output']]['measurements']):return False
    if not step.get('requires_confirmation',False):return True
    report=confirmation_report(state,step)
    fingerprint=hashlib.sha256(report).hexdigest()
    if state.get('confirmations',{}).get(step['id'],{}).get('fingerprint')==fingerprint:return True
    name='confirmation-'+step['id']+'-'+fingerprint+'.json'
    (folder/name).write_bytes(report)
    state['pending_confirmation']={'step':step['id'],'fingerprint':fingerprint,'report':name}
    transition=state['outputs'][step['output']].get('design_decision',{}).get('width_change')
    if transition:state['pending_confirmation']['width_change']=transition
    if checks.design_scope(state,step['id']):
        state['pending_confirmation']['scope']='sample_trial'
    state['status']='waiting_confirmation'
    publish(folder,state)
    return False


def _stage_inputs(folder, state, step):
    """在登记 CAD 调用前逐项核对上游。失败时保留已完成步骤和原始摘要。"""
    root = folder.resolve()
    inputs = {}
    for role, name in step['inputs'].items():
        record = state['outputs'][name]
        path = (root / record['file']).resolve()
        if path.parent != root:
            raise ValueError(f"工序 {step['id']} 的输入 {role} 超出运行目录")
        try:
            actual = digest(path)
        except OSError as error:
            raise ValueError(f"工序 {step['id']} 无法读取输入 {role}（{path.name}）") from error
        if actual != record['sha256']:
            raise ValueError(f"工序 {step['id']} 的输入 {role} 与登记版本不符（{path.name}）")
        inputs[role] = record
    return inputs


def drive(folder,state):
    """按依赖推进工序、验证出口并持久化运行状态；不操作COM对象。"""
    current_step=None
    execution=None
    def record_effect(record):
        if record['kind']=='scope':execution['effect_scope']=record['contract']
        else:execution.setdefault('saves' if record['kind']=='save' else 'documents',[]).append(record)
        publish(folder,state)
    try:
        for step in flow.ordered_steps(state['flow']):
            execution=None
            current_step=step['id']
            if step['id'] in state['completed']:
                if not stage_gate(folder,state,step):return state
                continue
            issue = design_parameters.source_issue(state['flow'],step)
            if issue:
                state.update(status='needs_input',failed_step=current_step,input_issues=[issue])
                state['events'].append(dict(event='design_source_missing',step=current_step,**issue))
                publish(folder,state)
                return state
            parameters=flow.resolve(step['parameters'],state['parameters'])
            inputs=_stage_inputs(folder,state,step)
            missing=design_parameters.missing_trial(state,step)
            if missing:
                state.update(status='waiting_parameter',pending_parameter=missing)
                state['events'].append({'event':'parameter_required',**missing})
                publish(folder,state)
                return state
            parameters,decision=design_parameters.prepare(step,parameters,state,inputs)
            for key, binding in decision.get('bindings',{}).items():
                if binding['origin']=='geometry':
                    state['parameters'][key]=binding['value']
                    state['parameter_sources'][key]='geometry'
                    state['events'].append({'event':'geometry_parameter','parameter':key,
                        'value':binding['value'],'attempt':len(state['attempts']),'step':step['id']})
            path=folder/(step['id']+'-'+uuid.uuid4().hex)
            # 先落盘调用身份；进程中断时仍能定位未返回的工序与候选文件。
            # phase记录调用边界，不推定CAD是否修改或是否已经补偿。
            execution={'id':path.name,'step':step['id'],'operation':step['operation'],
                       'attempt':len(state['attempts']),'parameters':parameters,
                       'inputs':inputs,'output_stem':path.name,'phase':'in_flight'}
            notice = design_parameters.trial_notice(state['flow'], step)
            if notice:
                decision['engineering_trial'] = notice
            if decision:execution['design_decision']=decision
            state.setdefault('executions',[]).append(execution)
            publish(folder,state)
            started = time.monotonic()
            try:
                with observe_effects(record_effect):
                    path,measured=cad_execution.execute(folder,step,parameters,inputs,path)
            finally:
                execution['elapsed_s'] = round(time.monotonic()-started, 3)
            q04 = measured.get('q04_measurement',{})
            if q04.get('direction_search'):
                decision['derived']['value_mm']=q04['signed_offsets_mm']
                decision['derived']['selected_signs']=q04['direction_search']['selected_signs']
            if 'stations' in measured:
                from .design_parameters import register_stations
                register_stations(decision,measured['stations'])
            if 'extension_solutions' in measured:
                decision['extension_solutions']=measured['extension_solutions']
            execution.update(phase='returned',file=path.name)
            publish(folder,state)
            state['outputs'][step['output']]={'file':path.name,'sha256':digest(path),'measurements':measured}
            if decision:state['outputs'][step['output']]['design_decision']=decision
            state['completed'].append(step['id'])
            execution.update(phase='output_registered',sha256=state['outputs'][step['output']]['sha256'])
            state['events'].append({'step':step['id'],'attempt':len(state['attempts']),'file':path.name})
            publish(folder,state)
            if not stage_gate(folder,state,step):return state
        state['status']='completed'
        publish(folder,state)
        return state
    except Exception as error:
        if execution is not None and execution['phase'] in {'in_flight','returned'}:
            execution.update(failed_phase=execution['phase'],phase='failed',error=str(error))
            if hasattr(error,'cad_cleanup'):execution['cleanup']=error.cad_cleanup
            if hasattr(error,'cad_save'):execution['save_failure']=error.cad_save
            if hasattr(error,'cad_document'):execution['document_failure']=error.cad_document
            if hasattr(error,'cad_native_command'):execution['native_command']=error.cad_native_command
        # 只在阶段副本未保存且文档已释放时提示重选，未知效果优先进入技术核对。
        if (isinstance(error,input_assets.InputSelectionError)
                and not any(r['status']!='closed' for r in getattr(error,'cad_cleanup',[]))
                and getattr(error,'cad_document',{}).get('phase','closed')=='closed'
                and not getattr(error,'cad_native_command',None)
                and not getattr(error,'cad_save',None)
                and (execution is None or not execution.get('saves'))):
            state['status']='needs_input';state['failed_step']=current_step
            state['input_issues']=[{'category':'input_geometry','binding':error.role,'message':str(error)}]
            state['events'].append({'event':'input_geometry_rejected','step':current_step,'binding':error.role})
            publish(folder,state)
            return state
        from .reference_rim import NineSweepUpdateError
        if isinstance(error, NineSweepUpdateError) and execution:
            execution['failure_kind']='nine_sweep_update'
            pending = _span_trial(state)
            if pending:
                state.update(status='waiting_parameter',pending_parameter=pending,failed_step=current_step)
                state['events'].append({'event':'parameter_required',**pending,'attempt':len(state['attempts'])})
                publish(folder,state)
                return state
        traceback.print_exc()
        state['status']='execution_error';state['error']=str(error);state['failed_step']=current_step
        state['events'].append({'event':'execution_error','step':current_step,'attempt':len(state['attempts']),'error':str(error)})
        publish(folder,state)
        return state


def start(definition,parameters,root,*,instruction=None):
    definition=flow.expand_spoke_layouts(definition)
    checks.engineering_report({'flow': definition, 'run_id': 'validation', 'revision': 0})
    ordered=flow.ordered_steps(definition)
    for step in ordered:
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',step['id']):raise ValueError('Invalid step ID')
        if step['operation'] not in {'datum','baffle','rim_segment','rim_bridge','spline_segment','combine','subtract','spoke','surface_spoke','surface_spoke_demo','mirror','clearance','coverage','solid_domains','edge_fillet','column_axis','plane_surface','circular_profile','symmetry_points','rim_guides','section_offset','section_profile','section_sources','section_pair_offsets','section_pair_profiles','reference_rim','rim_end_sections','reference_rim_bridges','rim_finish','design_inputs','native_symmetry','native_datum','native_reference_distance','native_guide','surface_guide','publish_references','place','reference_baffle_profile','reference_baffle_solid','reference_baffle_assembly','reference_spoke_locators','reference_spoke_bridges','reference_spoke_assembly'}:raise ValueError('Operation not implemented: '+step['operation'])
        if type(step.get('requires_confirmation',False)) is not bool:raise ValueError('requires_confirmation must be boolean')
        if step['operation']=='surface_spoke_demo' and definition.get('fixture_only') is not True:
            raise ValueError('Surface spoke demo is restricted to fixture_only workflows')
        checks.rules_for(step)
    if type(definition['max_attempts']) is not int or not 1 <= definition['max_attempts'] <= 4:raise ValueError('Invalid attempt budget')
    if not isinstance(definition.get('external_objects',{}),dict):raise ValueError('External objects must map logical IDs to manifests')
    values=validated_values(definition,parameters)
    folder=Path(root).resolve()/('steering-'+uuid.uuid4().hex)
    folder.mkdir(parents=True)
    state={'run_id':folder.name,'revision':0,'status':'running','flow':definition,
        'parameter_sources':design_parameters.initial_sources(definition,parameters,values),
        'parameters':values,'completed':[],'outputs':{},'attempts':[values.copy()],
        'events':[],'confirmations':{},'ds_status':'not_evaluated','execution_signature':execution_signature(),
        'flow_signature':hashlib.sha256(json.dumps(definition,sort_keys=True).encode()).hexdigest()}
    if instruction:
        state['instructions'] = [dict(instruction, revision=0)]
    with lock(folder):
        publish(folder,state)
        if not load_inputs(folder,state):return folder,state
        return folder,drive(folder,state)


def load_inputs(folder,state):
    def record_input_document(record):
        state['events'].append({'event':'input_document_effect','effect':record})
        publish(folder,state)
    try:
        with observe_effects(record_input_document):
            from .design_inputs import symmetry_spec
            definition = state['flow']
            records,issues=input_assets.load(folder, definition.get('external_objects',{}),
                roles=definition.get('input_roles'), symmetry=symmetry_spec(definition))
    except Exception as error:
        state['status']='execution_error';state['error']=str(error)
        if hasattr(error,'cad_cleanup'):
            state['events'].append({'event':'input_cleanup_failed','cleanup':error.cad_cleanup})
        if hasattr(error,'cad_document'):
            state['events'].append({'event':'input_document_effect','effect':error.cad_document})
        publish(folder,state);return False
    if issues:
        state['status']='needs_input';state['input_issues']=issues
        publish(folder,state);return False
    state['outputs'].update(records)
    state.pop('input_issues',None);state.pop('error',None)
    state['status']='running';publish(folder,state)
    return True


def _reject_recorded_uncertainty(state):
    """拒绝已记录的未返回、未登记产物或未释放文档；不修改尝试历史。"""
    for execution in state.get('executions', []):
        if execution.get('native_command',{}).get('status')=='unresolved':
            raise ValueError('CAD effects require reconciliation: native command result is unresolved')
        documents={item['id']:item for item in execution.get('documents',[])}
        if execution.get('document_failure'):
            item=execution['document_failure'];documents[item['id']]=item
        if any(item['phase']!='closed' for item in documents.values()):
            raise ValueError('CAD effects require reconciliation: document acquisition or release is unresolved')
        if execution['phase'] in {'in_flight', 'returned'}:
            raise ValueError('CAD effects require reconciliation: execution has no committed output')
        reconciled=execution.get('resolution',{}).get('disposition')=='isolated_outputs_abandoned'
        if execution.get('failed_phase') == 'returned' and not reconciled:
            raise ValueError('CAD effects require reconciliation: returned output was not registered')
        if not reconciled and (execution.get('save_failure') or (execution['phase']=='failed' and execution.get('saves'))):
            raise ValueError('CAD effects require reconciliation: failed execution reached document saving')
        if any(item['status'] != 'closed' for item in execution.get('cleanup', [])):
            raise ValueError('CAD effects require reconciliation: document ownership or cleanup is unresolved')
        if execution['phase']=='failed' and execution.get('effect_scope')!='isolated_stage_v1':
            raise ValueError('CAD effects require reconciliation: failed execution has no audited effect scope')
    if any(event.get('event') == 'input_cleanup_failed' for event in state['events']):
        raise ValueError('CAD effects require reconciliation: input document cleanup failed')
    documents={event['effect']['id']:event['effect'] for event in state['events']
               if event.get('event')=='input_document_effect'}
    if any(item['phase']!='closed' for item in documents.values()):
        raise ValueError('CAD effects require reconciliation: input document acquisition or release is unresolved')


def execution_recovery_report(folder,state):
    """只读核对失败/未返回调用及其磁盘候选；不接纳产物、不解除重试限制。"""
    try:
        _reject_recorded_uncertainty(state)
        reason=None
    except ValueError as error:
        reason=str(error)
    if state['status'] not in {'execution_error','running'} and reason is None:return None
    folder=Path(folder).resolve()
    executions=[item for item in state.get('executions',[]) if item['phase']!='output_registered']
    candidates={record['file']:record.get('sha256') for record in state['outputs'].values()}
    registered=set(candidates)
    for execution in executions:
        if execution.get('file'):candidates.setdefault(execution['file'],None)
        for record in execution.get('saves',[]):
            candidates[record['file']]=record.get('sha256',candidates.get(record['file']))
        stem=execution.get('output_stem')
        if stem:
            for suffix in ('.CATPart','.json','.stp'):
                name=stem+suffix
                # 未登记文件仅探查该调用的固定候选名，不遍历运行目录。
                path=(folder/name).resolve()
                if path.parent==folder and path.exists():candidates.setdefault(name,None)
    files=[]
    for name,expected in sorted(candidates.items()):
        path=(folder/name).resolve()
        record={'file':name,'registered_output':name in registered,'recorded_sha256':expected}
        if path.parent!=folder:
            record['status']='outside_run'
        else:
            try:
                actual=digest(path)
                record.update(status='present',actual_sha256=actual,
                              matches_recorded_hash=None if expected is None else actual==expected)
            except FileNotFoundError:record['status']='missing'
            except OSError as error:record.update(status='unreadable',error=str(error))
        files.append(record)
    results=[{'name':'执行状态核对','status':'pending',
              'reason':reason or state.get('error') or '调用尚未结束，继续观察同一次执行。',
              'next_action':'先确认原调用已结束，再核对文档及候选产物；本报告不触发重跑。'}]
    if reason is None and any(item.get('resolution') for item in executions):
        results[0].update(reason='失败阶段候选已保留并标记为不再使用，上游资产保持登记状态。',
                          next_action='使用当前revision提交显式重试，从新阶段副本重建；仍受版本、资产哈希及尝试预算约束。')
    labels={'present':'文件存在','missing':'文件缺失','unreadable':'文件暂不可读','outside_run':'文件引用越出运行目录，未读取'}
    for record in files:
        explanation=labels[record['status']]
        explanation+='；已登记的上游/阶段资产' if record['registered_output'] else '；未登记候选，不代表构造完成'
        if record.get('matches_recorded_hash') is False:explanation+='；与记录哈希不一致'
        results.append({'name':'文件核对：'+record['file'],'status':'pending','reason':explanation})
    command=None
    if state['status']=='execution_error':
        try:
            verify_versions(state)
            if len(state['attempts'])>=state['flow']['max_attempts']:
                raise ValueError('重试次数已用完。')
            if any(f['registered_output'] and f.get('matches_recorded_hash') is not True for f in files):
                raise ValueError('已登记文件缺失或发生变化，请核对上游资产。')
            if reason:
                preview={**state,'executions':[dict(item) for item in state.get('executions',[])]}
                _resolve_failed_outputs(preview,files,state['revision'])
                command='reconcile'
                results[0]['next_action']='核对并保留失败文件后，可另行选择重试。'
            else:
                command='retry'
                results[0]['next_action']='排除技术故障后，可按原参数显式重试。'
        except ValueError as error:
            results[0]['next_action']='暂不能重试。'+str(error)
    return {'kind':'execution_recovery','available_command':command,'run_id':state['run_id'],'revision':state['revision'],
            'step':state.get('failed_step'),'run_status':state['status'],
            'reconciliation_required':reason is not None,'results':results,'files':files,
            'executions':executions,
            'input_document_events':[event for event in state['events']
                                     if event.get('event') in {'input_document_effect','input_cleanup_failed'}],
            'scope':'只读状态与磁盘快照；不查询或修改CATIA，不证明文件可重开或几何通过，不解除重试限制。'}


def _resolve_failed_outputs(state,files,expected_revision):
    """对内存中的执行记录核对候选。预览使用副本，实际提交由持锁调用者负责。"""
    candidates={item['file']:item for item in files}
    resolved=[]
    for execution in state.get('executions',[]):
        if execution['phase']!='failed' or execution.get('resolution'):continue
        # 仅放弃当前阶段独立文件；其他文档、未知调用仍由共用准入检查拒绝。
        if execution.get('effect_scope')!='isolated_stage_v1':
            raise ValueError('Reconciliation requires audited isolated stage scope')
        if execution.get('saves') and not execution.get('documents'):
            raise ValueError('Saved stage has no document lifecycle evidence')
        stem=execution['output_stem']
        allowed={stem+suffix for suffix in ('.CATPart','.json','.stp')}
        names={item['file'] for item in execution.get('saves',[])}
        if execution.get('file'):names.add(execution['file'])
        names.update(name for name in allowed if name in candidates)
        if names-allowed:raise ValueError('Failed stage references files outside its output scope')
        records=[candidates[name] for name in sorted(names)]
        if any(item['registered_output'] or item['status'] not in {'present','missing'} for item in records):
            raise ValueError('Failed stage artifacts cannot be isolated')
        execution['resolution']={'disposition':'isolated_outputs_abandoned',
                                 'at_revision':expected_revision,'files':records}
        resolved.append(execution['id'])
    if not resolved:raise ValueError('No ended failed stage requires reconciliation')
    # 尚未落盘；任一文档或原生命令结果未知时整个核对失败，原状态保持不变。
    _reject_recorded_uncertainty(state)
    return resolved


def reconcile(folder,expected_revision):
    """隔离已结束的失败阶段产物，保留证据；下一次重试另建副本。"""
    folder=Path(folder).resolve()
    with lock(folder):
        state=read(folder/'state.json')
        if state['revision']!=expected_revision:raise ValueError('Stale revision')
        if state['status']!='execution_error':raise ValueError('Reconciliation requires execution_error')
        verify_versions(state)
        for record in state['outputs'].values():
            path=(folder/record['file']).resolve()
            if not path.is_relative_to(folder) or digest(path)!=record['sha256']:
                raise ValueError('Stage asset changed outside executor')
        report=execution_recovery_report(folder,state)
        resolved=_resolve_failed_outputs(state,report['files'],expected_revision)
        state['events'].append({'event':'failed_outputs_abandoned','executions':resolved,
                                'previous_revision':expected_revision})
        publish(folder,state)
        return state


def retry_inputs(folder,expected_revision):
    """补齐固定清单中的缺项后重试；沿用同一运行与尝试预算。"""
    folder=Path(folder).resolve()
    with lock(folder):
        state=read(folder/'state.json')
        if state['revision']!=expected_revision:raise ValueError('Stale revision')
        if state['status']!='needs_input' or state['completed']:raise ValueError('Run is not waiting for initial inputs')
        verify_versions(state)
        _reject_recorded_uncertainty(state)
        if not load_inputs(folder,state):return state
        return drive(folder,state)


def retry(folder,expected_revision):
    """环境故障修复后，同参重试未完成步骤；计入原运行预算。"""
    folder=Path(folder).resolve()
    with lock(folder):
        state=read(folder/'state.json')
        if state['revision']!=expected_revision:raise ValueError('Stale revision')
        if state['status']!='execution_error':raise ValueError('Technical retry requires execution_error')
        verify_versions(state)
        _reject_recorded_uncertainty(state)
        if len(state['attempts'])>=state['flow']['max_attempts']:raise ValueError('Attempt budget exhausted')
        for record in state['outputs'].values():
            if digest(folder/record['file'])!=record['sha256']:raise ValueError('Stage asset changed outside executor')
        plan=flow.rebuild_plan(state['flow'],set(),state['completed'])
        state['events'].append({'event':'technical_retry','failed_step':state.get('failed_step'),
                                'previous_error':state.get('error'),'attempt':len(state['attempts'])+1})
        state['attempts'].append(state['parameters'].copy())
        state.update(status='running',recovery=plan)
        state.pop('error',None);state.pop('failed_step',None)
        publish(folder,state)
        if not set(state['flow'].get('external_objects',{}))<=set(state['outputs']):
            if not load_inputs(folder,state):return state
        return drive(folder,state)


def _span_trial(state):
    """只对已释放、未保存的 9 点失败副本提供试验。几何上限不代表工程许可。"""
    from ai_cad.guide_chain import shared_contour
    definition = state['flow']
    if (not definition.get('design_policy',{}).get('new_input')
            or len(state['attempts']) >= definition['max_attempts'] or not state.get('executions')):
        return None
    last = state['executions'][-1]
    if (last.get('failure_kind') != 'nine_sweep_update' or last['phase']!='failed'
            or last.get('failed_phase')!='in_flight' or last.get('operation')!='reference_rim'
            or not last.get('documents') or last.get('document_failure',{}).get('phase','closed')!='closed'
            or last.get('native_command') or last.get('saves') or last.get('save_failure')):
        return None
    try:
        _reject_recorded_uncertainty(state)
        steps = {s['id']:s for s in definition['steps']}
        source = steps[last['step']]['inputs']['guides']
        guide = steps['rim_guides']
        if (guide['id'] not in state['completed'] or guide['output']!=source
                or not shared_contour(guide['parameters']['guides'])):
            return None
        measured = state['outputs'][source]['measurements']
        stations = measured['stations']
        nine = stations['nine']
        if (not measured.get('reopened_verified') or {'nine_cut_1','nine_cut_2'} &
                (nine['overrides'].keys() | state.get('embedded_trials',{}).keys())):
            return None
        length, center = nine['source_length_mm'], nine['station_ratio']
        lo, hi = nine['cut_ratios']
        left, right = stations['twelve']['cut_ratios'][0], 1-stations['six']['cut_ratios'][0]
        if not (0 < left < lo < center < hi < right < 1 and math.isfinite(length) and length>0
                and abs(lo+hi-2*center)*length <= .001):
            return None
        limit = min(center-left,right-center)*length
        current = (hi-lo)*length/2
    except (KeyError,TypeError,ValueError,IndexError):
        return None
    return dict(step=guide['id'],failed_step=last['step'],recovery=True,parameter='nine_half_span_mm',
                unit='mm',label='9 点单侧试验跨度',previous_mm=current,exclusive_limit_mm=limit,
                reason=f'第 13 步 9 点扫掠未更新，原因待核。当前单侧 {current:.6f} mm。'
                       f'可指定大于 0 且小于 {limit:.6f} mm 的本次试验值，从第 05 步重算两个切口。'
                       '该范围只保证留出桥接区，工程许可范围待定。')


def plan_resume(state, changes):
    """提交前和持有运行锁时分别检查，失败阶段必须随本次改参重算。"""
    if state['status']=='needs_input':raise ValueError('Resolve initial inputs with retry_inputs before changing design parameters')
    verify_versions(state)
    _reject_recorded_uncertainty(state)
    if state['status']=='waiting_parameter':
        pending=state['pending_parameter']
        if set(changes)!={pending['parameter']}:
            raise ValueError('请仅填写当前缺少的试验参数')
        if pending.get('recovery'):
            if pending != _span_trial(state):
                raise ValueError('扫掠试验条件已变化，请核对失败记录和引导线')
            span = changes['nine_half_span_mm']
            if type(span) not in (float,int) or not 0 < span < pending['exclusive_limit_mm']:
                raise ValueError('试验跨度须为正且两侧都要留出桥接区')
            prior = [pending['previous_mm']]
            for event in state['events']:
                if event.get('event')=='parameter_retry' and event.get('parameter')=='nine_half_span_mm':
                    prior.extend((event['previous_mm'],event['value']))
            if any(abs(span-old)<=.001 for old in prior):
                raise ValueError('该跨度已试验，请更换跨度')
            plan = flow.rebuild_plan(state['flow'],set(),state['completed'],changed_steps={pending['step']})
            return state['parameters'].copy(),plan
        if pending.get('embedded'):
            design_parameters.validate_embedded(state,changes)
            return state['parameters'].copy(),None
        values=validated_values(state['flow'],changes,state['parameters'])
        plan=flow.rebuild_plan(state['flow'],set(changes),state['completed'])
        if plan['invalidated'] or plan['execute'][0]!=pending['step']:
            raise ValueError('试验参数与当前工序不一致')
        return values,plan
    if state['status'] not in {'completed','waiting_confirmation','check_failed'}:
        raise ValueError('Parameter change requires completed, waiting_confirmation or check_failed')
    if len(changes)!=1:raise ValueError('Change one design parameter per call')
    if len(state['attempts'])>=state['flow']['max_attempts']:raise ValueError('Attempt budget exhausted')
    values=validated_values(state['flow'],changes,state['parameters'])
    if flow.effective_candidate(state,values,changes) in flow.effective_attempts(state):raise ValueError('Parameter candidate already attempted')
    plan=flow.rebuild_plan(state['flow'],set(changes),state['completed'])
    if state['status']=='check_failed' and state.get('check',{}).get('step') not in plan['invalidated']:
        raise ValueError('改参必须影响当前检查失败的步骤，请查看阶段报告后重新选择参数。')
    return values, plan


def resume(folder,expected_revision,changes,*,instruction=None):
    folder=Path(folder).resolve()
    with lock(folder):
        state=read(folder/'state.json')
        if state['revision']!=expected_revision:raise ValueError('Stale revision')
        values,plan=plan_resume(state,changes)
        if instruction:
            state.setdefault('instructions', []).append(dict(instruction, revision=expected_revision,
                previous={key: state['parameters'].get(key) for key in changes}))
        for record in state['outputs'].values():
            if digest(folder/record['file'])!=record['sha256']:raise ValueError('Stage asset changed outside executor')
        retry_detail = {}
        if state['status']=='waiting_parameter' and state['pending_parameter'].get('recovery'):
            pending = state.pop('pending_parameter')
            state.setdefault('embedded_trials',{}).update(changes)
            retry_detail = dict(value=changes[pending['parameter']],previous_mm=pending['previous_mm'],
                                origin='explicit_trial',failed_step=pending['failed_step'])
        elif state['status']=='waiting_parameter':
            # 首次使用前补值，没有失败的 CAD 尝试，保留确认及技术重试预算。
            pending=state.pop('pending_parameter')
            key=pending['parameter']
            if pending.get('embedded'):
                state.setdefault('embedded_trials',{})[key]=changes[key]
            else:
                state['parameter_sources'][key]='explicit_trial'
            state['events'].append({'event':'explicit_trial',**pending,'value':changes[key],
                                    'attempt':len(state['attempts']),
                                    'revision':expected_revision})
            state.update(parameters=values,status='running')
            publish(folder,state)
            return drive(folder,state)
        for step_id in plan['invalidated']:
            state.get('check_reports',{}).pop(step_id,None)
            previous=state.get('confirmations',{}).pop(step_id,None)
            if previous:state['events'].append({'event':'confirmation_invalidated','step':step_id,**previous})
        state.pop('pending_confirmation',None)
        state['completed']=list(plan['retained'])
        for name in plan['affected_outputs']:state['outputs'].pop(name,None)
        if not retry_detail:
            state.setdefault('parameter_sources',{}).update({n:'revision' for n in changes})
        state.update(parameters=values,status='running',recovery=plan)
        state.pop('check',None);state.pop('error',None)
        state.pop('failed_step',None)
        state['events'].append({'event':'parameter_retry','parameter':next(iter(changes)),**retry_detail,
                                'attempt':len(state['attempts'])+1,'invalidated':list(plan['invalidated'])})
        state['attempts'].append(values.copy())
        publish(folder,state)
        return drive(folder,state)


def confirm(folder,expected_revision,fingerprint,confirmed_by,*,width_change=None):
    """宿主提交人工确认；确认人身份认证由宿主承担，不由字符串提供。"""
    folder=Path(folder).resolve()
    with lock(folder):
        state=read(folder/'state.json')
        if state['revision']!=expected_revision:raise ValueError('Stale revision')
        if state['status']!='waiting_confirmation':raise ValueError('Run is not waiting for confirmation')
        verify_versions(state)
        if not isinstance(confirmed_by,str) or not confirmed_by.strip():raise ValueError('Confirmation attribution required')
        pending=state['pending_confirmation']
        if fingerprint!=pending['fingerprint']:raise ValueError('Stale confirmation fingerprint')
        for record in state['outputs'].values():
            if digest(folder/record['file'])!=record['sha256']:raise ValueError('Stage asset changed outside executor')
        step=next(s for s in state['flow']['steps'] if s['id']==pending['step'])
        if hashlib.sha256(confirmation_report(state,step)).hexdigest()!=fingerprint or digest(folder/pending['report'])!=fingerprint:
            raise ValueError('Confirmation report or inputs changed')
        expected=state['outputs'][step['output']].get('design_decision',{}).get('width_change')
        if width_change != expected:
            raise ValueError('辐条定位前必须明确同意本次辐板宽度变化')
        approval={'fingerprint':fingerprint,'confirmed_by':confirmed_by.strip(),'report':pending['report']}
        if expected:approval['width_change']=expected
        state.setdefault('confirmations',{})[step['id']]=approval
        state['events'].append({'event':'confirmed','step':step['id'],**approval})
        state.pop('pending_confirmation');state['status']='running'
        publish(folder,state)
        return drive(folder,state)
