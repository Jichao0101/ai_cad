"""导出可复核的开发阶段移交包；不授予工程发布状态。"""
import hashlib,json,shutil
from ai_cad.engineering_report import render_html
from ai_cad.report_files import exports
from pathlib import Path
from . import runtime


def export(folder,expected_revision,asset_id,destination):
    folder=Path(folder).resolve();destination=Path(destination).resolve()
    if destination==folder or destination.is_relative_to(folder) or folder.is_relative_to(destination):
        raise ValueError('Handover destination must be separate from the run directory')
    with runtime.lock(folder):
        state=runtime.read(folder/'state.json')
        if state['revision']!=expected_revision:raise ValueError('Stale revision')
        if state['status']!='completed':raise ValueError('Handover requires a completed configured flow')
        if state.get('flow_signature')!=hashlib.sha256(json.dumps(state['flow'],sort_keys=True).encode()).hexdigest():
            raise ValueError('Flow version changed or checkpoint lacks a flow signature')
        if asset_id not in state['outputs']:raise ValueError('Unknown handover asset')
        selected=state['outputs'][asset_id]
        if Path(selected['file']).suffix.lower()!='.catpart':raise ValueError('Handover asset must be a CATPart')
        for record in state['outputs'].values():
            if runtime.digest(folder/record['file'])!=record['sha256']:raise ValueError('Stage asset changed outside executor')
        expected_files={selected['file']:selected['sha256']}
        for step in state['flow']['steps']:
            if step['operation']=='solid_domains':
                record=state['outputs'][step['output']]
                expected_files[record['file']]=record['sha256']
            elif step['operation'] in {'clearance','coverage'}:
                # 距离/覆盖结论需能独立复算，携带测量记录及实际输入实体。
                for object_id in [step['output'],*step['inputs'].values()]:
                    record=state['outputs'][object_id]
                    expected_files[record['file']]=record['sha256']
        for step_id,record in state.get('check_reports',{}).items():
            if runtime.digest(folder/record['file'])!=record['sha256']:raise ValueError('Check report changed')
            report=runtime.read(folder/record['file'])
            step=next(s for s in state['flow']['steps'] if s['id']==step_id)
            if not report['passed'] or report['output']!=state['outputs'][step['output']]:
                raise ValueError('Check report does not match current completed output')
            expected_files[record['file']]=record['sha256']
        for step_id,approval in state.get('confirmations',{}).items():
            name='confirmation-'+step_id+'-'+approval['fingerprint']+'.json'
            if runtime.digest(folder/name)!=approval['fingerprint']:raise ValueError('Confirmation report changed')
            expected_files[name]=approval['fingerprint']
        # 保留运行时报告，不用导出时的新目录/规则重算历史工程结论。
        engineering = state.get('engineering_report')
        if state['flow'].get('engineering_checks') and engineering is None:
            raise ValueError('Registered engineering checks require a saved report')
        if engineering is not None:
            if (engineering['run_id'] != state['run_id'] or engineering['revision'] != state['revision']
                    or engineering['ds_status'] != state['ds_status']):
                raise ValueError('Engineering report does not match current run revision')
            for result in engineering['results']:
                for evidence in result.get('measurement_evidence', []):
                    matching = [record for record in state['outputs'].values()
                                if record['file'] == evidence['file'] and record['sha256'] == evidence['sha256']]
                    if not matching:
                        raise ValueError('Engineering evidence does not match current output')
                    expected_files[evidence['file']] = evidence['sha256']
        destination.mkdir(parents=True,exist_ok=False)
        files={}
        for name,expected_hash in expected_files.items():
            shutil.copyfile(folder/name,destination/name)
            copied_hash=runtime.digest(destination/name)
            if copied_hash!=expected_hash:raise ValueError('Asset changed during export')
            files[name]=copied_hash
        basis_files=[]
        for step in state['flow']['steps']:
            if step['operation']=='datum' and step['output'] in state['outputs']:
                record=state['outputs'][step['output']]
                shutil.copyfile(folder/record['file'],destination/record['file'])
                if runtime.digest(destination/record['file'])!=record['sha256']:raise ValueError('Basis changed during export')
                files[record['file']]=record['sha256'];basis_files.append(record['file'])
        if engineering is not None:
            downloads = exports(engineering, 'handover.json', 'engineering-checks')
            for name, content in downloads.items():
                (destination/name).write_bytes(content)
                files[name] = runtime.digest(destination/name)
            html = render_html(engineering, 'handover.json', downloads)
            report_path = destination/'engineering-checks.html'
            report_path.write_text(html, encoding='utf-8')
            files[report_path.name] = runtime.digest(report_path)
        manifest={'release_status':'development_only','fixture_only':state['flow'].get('fixture_only',False),
                  'run_id':state['run_id'],'revision':state['revision'],'workflow_status':state['status'],
                  'flow_signature':state['flow_signature'],'execution_signature':state.get('execution_signature'),
                  'asset_id':asset_id,'model_file':selected['file'],'basis_files':basis_files,
                  'parameters':state['parameters'],'parameter_specs':state['flow']['parameters'],
                  'ds_status':state['ds_status'],'engineering_report':engineering,
                  'confirmations':state.get('confirmations',{}),
                  'check_reports':state.get('check_reports',{}),'asset_measurements':selected['measurements'],
                  'input_versions':{name:record['sha256'] for name,record in state['outputs'].items()},
                  'unverified_scope':['Actual CAS engineering acceptance','Complete applicable DS','CAE material addition','Frozen-region verification'],
                  'files':files}
        (destination/'handover.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
        text=(f"# 方向盘开发阶段移交\n\n运行：{state['run_id']}，revision：{state['revision']}。\n\n"
              f"模型：{selected['file']}。参数、基准、报告和文件哈希见 handover.json。\n\n"
              f"配置流程状态：{state['status']}；DS状态：{state['ds_status']}；机制夹具：{manifest['fixture_only']}。\n\n"
              "本包仅用于开发复核。真实CAS验收、完整DS、CAE加料和冻结区验证尚未在本移交接口中获得验收证明，不能作为正式工程发布。\n")
        if engineering is not None:
            text += '\n## 工程检查明细\n\n'
            for result in engineering['results']:
                text += (f"- {result['id']} {result['name']}：{result['status']}。"
                         f"原因：{result.get('reason', '')}；下一动作：{result.get('next_action', '')}。\n")
                for rule in result.get('rule_results', []):
                    text += (f"  - {rule['id']}：{rule['status']}；目标{rule['target_mm']} mm，"
                             f"实际{rule.get('actual_mm')} mm，偏差{rule.get('deviation_mm')} mm。\n")
            for gap in engineering.get('scope_gaps', []):
                text += f"- 范围缺项：{gap.get('subject', '')}；{gap.get('reason', '')}。\n"
        (destination/'README.md').write_text(text,encoding='utf-8')
        return {'directory':str(destination),'manifest':str(destination/'handover.json'),
                'release_status':'development_only','model_file':selected['file'],'files':len(files)}
