"""统一开发验收入口：跨进程构建、检查失败恢复、复验及移交，最终模型保持打开。"""
import json,subprocess,sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from ai_cad.steering_wheel import runtime


def main():
    import pythoncom,win32com.client
    root=Path(__file__).resolve().parents[2]
    output=root/'runs'/datetime.now().strftime('steering-integrated-%Y%m%d-%H%M%S-%f');output.mkdir(parents=True)
    definition=root/'tests/fixtures/steering_integrated_flow.json'
    # 所有建模/恢复/移交均经过交付CLI；JSON请求保留，方便检查和复跑。
    def command(name,label,request,expected_error=None):
        path=output/(label+'.json');path.write_text(json.dumps(request,ensure_ascii=False,indent=2),encoding='utf-8')
        process=subprocess.run([sys.executable,'-X','utf8',str(root/'tests/cad/support/steering_cli.py'),name,str(path)],capture_output=True,text=True,encoding='utf-8')
        if expected_error is not None:
            assert process.returncode!=0 and expected_error in process.stderr,process.stderr
            state={'status':'rejected','returncode':process.returncode,'error':process.stderr}
        else:
            if process.returncode:raise RuntimeError(process.stderr)
            state=json.loads(process.stdout)
        (output/(label+'-result.json')).write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
        print(label+': '+state.get('status',state.get('release_status','described')),flush=True)
        return state
    command('describe','describe',{'flow':str(definition)})
    first=command('start','start',{'flow':str(definition),'runs_root':str(output/'builds'),'parameters':{'section_radius_mm':5.0}})
    assert first['status']=='check_failed' and first['check']['step']=='union',first.get('error')
    assert 'published_skeleton' not in first['outputs']
    retained={key:first['outputs'][key] for key in ['basis','baffle_part','half_spoke','spoke_part','environment_blank_part','environment_part','platform_part','uncut_half_spoke','spoke_slot_tool_part']}
    state=command('resume','resume',{'run_directory':first['run_directory'],'expected_revision':first['revision'],'parameter_changes':{'section_radius_mm':5.5}})
    assert state['status']=='completed',state.get('error')
    assert state['run_id']==first['run_id'] and state['attempts']==[first['parameters'],state['parameters']]
    assert state['recovery']['execute']==['rim_first','rim_second','rim_bridge','rim','rim_mirror','union','clearance','domains','publications']
    folder=Path(state['run_directory'])
    assert all(state['outputs'][key]==record and runtime.digest(folder/record['file'])==record['sha256'] for key,record in retained.items())
    assert state['flow']==first['flow'] and state['flow_signature']==first['flow_signature']
    assert state['outputs']['step_evidence']['measurements']['step_solid_count']==1
    slot_removed=state['outputs']['half_spoke']['measurements']['removed_volume_mm3']
    assert abs(slot_removed-4*10*state['parameters']['thickness_mm']/2)<1e-6
    assert abs(state['outputs']['spoke_part']['measurements']['volume_mm3']-2*state['outputs']['half_spoke']['measurements']['volume_mm3'])<1e-6
    volume=state['outputs']['skeleton_part']['measurements']['volume_mm3']
    gap=state['outputs']['clearance_report']['measurements']['minimum_distance_mm']
    assert gap>=4
    clean=command('start','clean',{'flow':str(definition),'runs_root':str(output/'clean'),'parameters':state['parameters']})
    assert clean['status']=='completed',clean.get('error')
    assert abs(clean['outputs']['skeleton_part']['measurements']['volume_mm3']-volume)<1e-6
    assert abs(clean['outputs']['clearance_report']['measurements']['minimum_distance_mm']-gap)<1e-6
    # 在独立的干净构建运行上测试“成功后再次失败”，原成功运行保持可移交。
    old_publication=clean['outputs']['published_skeleton']
    rejected=command('resume','reject-after-success',{'run_directory':clean['run_directory'],
        'expected_revision':clean['revision'],'parameter_changes':{'section_radius_mm':6.0}})
    assert rejected['status']=='check_failed' and rejected['check']['step']=='union',rejected.get('error')
    assert rejected['check']['actual']>rejected['check']['maximum']
    assert rejected['flow_signature']==clean['flow_signature']
    assert not {'published_skeleton','step_evidence','clearance_report'} & set(rejected['outputs'])
    assert not {'clearance','domains','publications'} & set(rejected.get('check_reports',{}))
    rejected_folder=Path(rejected['run_directory']);rejected_hash=runtime.digest(rejected_folder/'state.json')
    # 历史模型仍在磁盘，但不得作为当前结果通过handover导出。
    assert runtime.digest(rejected_folder/old_publication['file'])==old_publication['sha256']
    blocked_destination=output/'rejected-handover'
    command('handover','reject-handover',{'run_directory':str(rejected_folder),'expected_revision':rejected['revision'],
        'asset_id':'published_skeleton','destination':str(blocked_destination)},expected_error='completed configured flow')
    assert not blocked_destination.exists() and runtime.digest(rejected_folder/'state.json')==rejected_hash
    before=runtime.digest(folder/'state.json')
    delivery=command('handover','handover',{'run_directory':str(folder),'expected_revision':state['revision'],'asset_id':'published_skeleton','destination':str(output/'handover')})
    assert runtime.digest(folder/'state.json')==before
    manifest=runtime.read(delivery['manifest']);target=Path(delivery['directory'])
    assert all(runtime.digest(target/name)==digest for name,digest in manifest['files'].items())
    assert any(name.endswith('.stp') for name in manifest['files'])
    assert len(manifest['check_reports'])==3 and manifest['ds_status']=='not_evaluated'
    for key in ['skeleton_part','environment_part','clearance_report']:
        assert state['outputs'][key]['file'] in manifest['files']
    app=win32com.client.GetActiveObject('CATIA.Application');doc=app.Documents.Open(str(target/delivery['model_file']))
    try:
        part=doc.Part;pubs=doc.Product.Publications
        measured=doc.GetWorkbench('SPAWorkbench').GetMeasurable(pubs.Item('SkeletonSolid').Valuation).Volume*1e9
        assert abs(measured-volume)<1e-6
        assert pubs.Item('DesignAxis').Valuation.DisplayName
        assert part.FindObjectByName('Stage_spoke').Shapes.Item('Subtract_tool').Name=='Subtract_tool'
        assert part.FindObjectByName('Stage_spoke').Shapes.Item('B60_StageMirror').Name=='B60_StageMirror'
        platform=part.FindObjectByName('Stage_platform')
        assert platform.Shapes.Count==1
        platform_measure=doc.GetWorkbench('SPAWorkbench').GetMeasurable(part.CreateReferenceFromObject(platform))
        assert abs(platform_measure.Volume*1e9-288)<1e-6
        values=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*3)
        platform_measure._oleobj_.Invoke(platform_measure._oleobj_.GetIDsOfNames('GetCOG'),0,1,0,values)
        platform_center=list(values.value)
        assert max(abs(a-b) for a,b in zip(platform_center,[12,8,6]))<1e-6
        assert [part.MainBody.Shapes.Item(i).Name for i in range(1,part.MainBody.Shapes.Count+1)]==[
            'Combine_baffle','Combine_rim','Combine_spoke','Combine_platform']

        selection=doc.Selection
        for i in range(1,part.Bodies.Count+1):
            body=part.Bodies.Item(i);selection.Clear();selection.Add(body)
            assert selection.VisProperties.GetShow()==(0,0 if body.Name==part.MainBody.Name else 1)
        selection.Clear();doc.Activate();app.Visible=True
        viewer=app.ActiveWindow.ActiveViewer;view=viewer.Viewpoint3D
        view.PutSightDirection((0.0,0.0,-1.0));view.PutUpDirection((0.0,1.0,0.0))
        viewer.Viewpoint3D=view;viewer.Reframe();viewer.Update()
    except Exception:
        doc.Close();raise
    report={'passed':True,'fixture_only':True,'run_id':state['run_id'],'run_directory':str(folder),
        'initial_volume_mm3':first['outputs']['skeleton_part']['measurements']['volume_mm3'],
        'updated_volume_mm3':volume,'reopened_volume_mm3':measured,'recovery':state['recovery'],
        'retained_assets_unchanged':True,'clean_build_matches':True,'rules_unchanged':True,
        'obsolete_publication_export_rejected':True,'negative_run_directory':str(rejected_folder),
        'single_spoke_removed_volume_mm3':slot_removed,'slot_mirrored_with_spoke':True,
        'asymmetric_platform_center_mm':platform_center,'platform_volume_mm3':288,'platform_not_mirrored':True,
        'step_solid_count':1,'minimum_clearance_mm':gap,'handover':delivery,'model_kept_open':True,'ds_status':'not_evaluated'}
    (output/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
