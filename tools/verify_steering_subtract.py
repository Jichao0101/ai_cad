"""实测原生减料、实体覆盖检查及两类检查失败后的参数恢复。"""
import json,sys
from pathlib import Path
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from projects.steering_wheel import runtime,handover,coverage


def main():
    import win32com.client
    root=Path(__file__).resolve().parents[1]
    output=root/'runs'/datetime.now().strftime('steering-subtract-%Y%m%d-%H%M%S-%f')
    definition=runtime.read(root/'tests/fixtures/steering_baffle_flow.json')
    definition['parameters']={'depth_mm':{'default':5,'min':1,'max':9,'unit':'mm'}}
    stock=definition['steps'][1]
    stock.pop('check')
    stock['parameters']={'outline':[[0,0],[10,0],[10,10],[0,10]],'thickness_mm':10}
    definition['steps'].extend([
        {'id':'tool','operation':'baffle','inputs':{'basis':'basis'},'output':'tool_part',
         'parameters':{'outline':[[5,0],[15,0],[15,10],[5,10]],'thickness_mm':{'parameter':'depth_mm'}}},
        {'id':'slot','operation':'subtract','inputs':{'tool':'tool_part','stock':'baffle_part'},
         'output':'slotted_part','parameters':{},
         'check':{'measurement':'removed_volume_mm3','minimum':350,'source':'recovery fixture only, not DS'}}])
    folder,state=runtime.start(definition,{},output)
    assert state['status']=='check_failed',state.get('error')
    initial=state['outputs']['slotted_part']['measurements']
    assert abs(initial['removed_volume_mm3']-250)<1e-5
    retained=dict(state['outputs']['baffle_part'])
    state=runtime.resume(folder,state['revision'],{'depth_mm':8})
    assert state['status']=='completed',state.get('error')
    assert state['recovery']['execute']==['tool','slot']
    assert state['outputs']['baffle_part']==retained
    assert runtime.digest(folder/retained['file'])==retained['sha256']
    measured=state['outputs']['slotted_part']['measurements']
    assert abs(measured['removed_volume_mm3']-400)<1e-5
    clean_folder,clean=runtime.start(definition,{'depth_mm':8},output)
    assert clean['status']=='completed',clean.get('error')
    assert abs(clean['outputs']['slotted_part']['measurements']['volume_mm3']-measured['volume_mm3'])<1e-5
    # 用同一执行器验证覆盖不足→改厚度→恢复，不通过放宽检查条件获得成功。
    coverage_flow=runtime.read(root/'tests/fixtures/steering_baffle_flow.json')
    coverage_flow['steps'][1].pop('check')
    coverage_flow['steps'].extend([
        {'id':'required','operation':'baffle','inputs':{'basis':'basis'},'output':'required_part',
         'parameters':{'outline':[[5,5],[15,5],[15,15],[5,15]],'thickness_mm':10}},
        {'id':'coverage','operation':'coverage','inputs':{'target':'baffle_part','required':'required_part'},
         'output':'coverage_report','parameters':{},'checks':[{
             'id':'fixture-coverage','measurement':'uncovered_volume_mm3','maximum':1e-6,
             'unit':'mm3','source':'solid coverage fixture only, not CAE or DS','version':'1'}]}])
    coverage_folder,coverage_first=runtime.start(coverage_flow,{},output)
    assert coverage_first['status']=='check_failed' and coverage_first['check']['step']=='coverage',coverage_first.get('error')
    assert abs(coverage_first['check']['actual']-160)<1e-6
    coverage_records=dict(coverage_first['outputs'])
    coverage_state=runtime.resume(coverage_folder,coverage_first['revision'],{'thickness_mm':10})
    assert coverage_state['status']=='completed',coverage_state.get('error')
    assert coverage_state['recovery']['execute']==['baffle','coverage']
    assert coverage_state['flow_signature']==coverage_first['flow_signature']
    assert coverage_state['outputs']['required_part']==coverage_records['required_part']
    assert all(runtime.digest(coverage_folder/r['file'])==r['sha256'] for r in coverage_records.values())
    coverage_value=coverage_state['outputs']['coverage_report']['measurements']['uncovered_volume_mm3']
    assert coverage_value<=1e-6
    _,coverage_clean=runtime.start(coverage_flow,{'thickness_mm':10},output)
    assert coverage_clean['status']=='completed',coverage_clean.get('error')
    assert abs(coverage_clean['outputs']['coverage_report']['measurements']['uncovered_volume_mm3']-coverage_value)<1e-6
    app=win32com.client.GetActiveObject('CATIA.Application')
    delivery=handover.export(coverage_folder,coverage_state['revision'],'baffle_part',output/'coverage-handover')
    manifest=runtime.read(delivery['manifest'])
    for key in ['baffle_part','required_part','coverage_report']:
        assert coverage_state['outputs'][key]['file'] in manifest['files']
    replay=coverage.measure(app,output/'coverage-handover'/coverage_state['outputs']['baffle_part']['file'],
                            output/'coverage-handover'/coverage_state['outputs']['required_part']['file'])
    assert abs(replay['uncovered_volume_mm3']-coverage_value)<1e-6
    doc=app.Documents.Open(str(folder/state['outputs']['slotted_part']['file']))
    part=doc.Part
    def volume():
        return doc.GetWorkbench('SPAWorkbench').GetMeasurable(part.CreateReferenceFromObject(part.MainBody)).Volume*1e9
    reopened=volume()
    assert abs(reopened-600)<1e-5
    part.FindObjectByName('Stage_tool').Shapes.Item('B20_Thickness').FirstLimit.Dimension.Value=7
    part.Update()
    edited=volume()
    assert abs(edited-650)<1e-5
    doc.SaveAs(str(output/'EditableSubtraction.CATPart'))
    app.Visible=True;doc.Activate();app.ActiveWindow.ActiveViewer.Reframe()
    report={'fixture_only':True,'initial':initial,'updated':measured,'reopened_volume_mm3':reopened,
            'edited_volume_mm3':edited,'recovery':state['recovery'],'stock_unchanged':True,
            'coverage_run_directory':str(coverage_folder),'coverage_initial_uncovered_mm3':160,
            'coverage_updated_uncovered_mm3':coverage_value,'coverage_recovery':coverage_state['recovery'],
            'coverage_source_files_unchanged':True,'coverage_clean_build_matches':True,
            'coverage_handover_replay_matches':True,'coverage_handover':delivery,
            'clean_build_matches':True,'passed':True,'run_directory':str(folder)}
    (output/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report),flush=True)


if __name__=='__main__':main()
