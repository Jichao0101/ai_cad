"""由执行器状态派生阶段目录；索引不是第二套运行状态，不复制CATPart。"""
import json
from ai_cad.publication import replace_metadata
from .engineering_report import render_html
from .report_files import exports
from .steering_wheel import flow, runtime


def write_index(folder, state):
    recovery=runtime.execution_recovery_report(folder,state)
    recovery_record=None
    if recovery is not None:
        path=folder/'execution-recovery.json'
        temporary=folder/'execution-recovery.json.tmp'
        temporary.write_text(json.dumps(recovery,ensure_ascii=False,indent=2),encoding='utf-8')
        replace_metadata(temporary, path)
        recovery_record={'file':'../../'+path.name,'sha256':runtime.digest(path)}
    engineering_html = None
    if state.get('engineering_report') is not None:
        report = state['engineering_report']
        if report['run_id'] != state['run_id'] or report['revision'] != state['revision']:
            raise ValueError('Engineering report does not match stage revision')
        stem = f"engineering-checks-r{state['revision']}"
        snapshot = stem+'.json'
        documents = exports(report, snapshot, stem)
        documents[snapshot] = json.dumps(report, ensure_ascii=False, indent=2).encode('utf-8')
        downloads = {}
        for name, content in documents.items():
            path = folder/name
            temporary = folder/(name+'.tmp')
            temporary.write_bytes(content)
            replace_metadata(temporary, path)
            downloads[path.suffix[1:]] = {'file':'../../'+name, 'sha256':runtime.digest(path)}
        path = folder/'engineering-checks.html'
        temporary = folder/'engineering-checks.html.tmp'
        temporary.write_text(render_html(report, 'state.json', documents), encoding='utf-8')
        replace_metadata(temporary, path)
        engineering_html = {'file': '../../'+path.name, 'sha256': runtime.digest(path),
                            'scope': 'whole run at current revision; not this stage alone'}
    groups=[];current=[]
    for step in flow.ordered_steps(state['flow']):
        current.append(step)
        if step.get('requires_confirmation'):
            groups.append(current);current=[]
    if current:groups.append(current)
    stages=[]
    for number, steps in enumerate(groups, 1):
        records=[]
        for step in steps:
            if step['id'] not in state['completed']:continue
            output=state['outputs'][step['output']]
            records.append({'kind':'output','step':step['id'],**output})
            report=state.get('check_reports',{}).get(step['id'])
            if report:records.append({'kind':'check','step':step['id'],**report})
            approved=state.get('confirmations',{}).get(step['id'])
            if approved and approved.get('report'):
                records.append({'kind':'confirmation','step':step['id'],'file':approved['report'],'sha256':approved['fingerprint']})
        pending=state.get('pending_confirmation')
        if pending and pending['step'] in {s['id'] for s in steps}:
            records.append({'kind':'confirmation','step':pending['step'],'file':pending['report'],'sha256':pending['fingerprint']})
        for record in records:
            path=(folder/record['file']).resolve()
            if not path.is_relative_to(folder.resolve()) or runtime.digest(path)!=record['sha256']:
                raise ValueError('Stage asset missing or changed')
            record['file']='../../'+record['file']
        exit_step=steps[-1]['id']
        stage={'stage':number,'exit_step':exit_step,'run_id':state['run_id'],'revision':state['revision'],
               'run_status':state['status'],'completed_steps':[s['id'] for s in steps if s['id'] in state['completed']],
               'confirmation':state.get('confirmations',{}).get(exit_step),'artifacts':records,
               'authority':'../../state.json'}
        if state.get('engineering_report') is not None:
            stage['engineering_report'] = state['engineering_report']
            stage['engineering_html'] = engineering_html
            stage['engineering_downloads'] = downloads
        if recovery_record is not None:stage['execution_recovery']=recovery_record
        directory=folder/'stages'/('stage-%02d'%number);directory.mkdir(parents=True,exist_ok=True)
        temporary=directory/'index.tmp'
        temporary.write_text(json.dumps(stage,ensure_ascii=False,indent=2),encoding='utf-8')
        replace_metadata(temporary, directory/'index.json')
        stages.append({'stage':number,'exit_step':exit_step,'index':str((directory/'index.json').relative_to(folder))})
    (folder/'stages/README.md').write_text(
        '# 阶段产物与报告\n\n各stage目录的index.json指向本运行原始产物，不复制CATPart。'
        '索引随每次命令刷新；以state.json的revision与确认记录为准，旧索引不得作为继续执行依据。\n',encoding='utf-8')
    return stages
