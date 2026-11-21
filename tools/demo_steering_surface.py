"""曲面辐条主演示：固定示例检查失败后改参恢复，保留成功CATIA窗口。"""
import argparse,json,sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from projects.steering_wheel import runtime,publications


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-directory',type=Path,help='继续本演示已有的失败运行，不重建保留分支')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    definition=runtime.read(root/'tests/fixtures/steering_surface_demo_flow.json')
    if args.run_directory:
        folder=args.run_directory.resolve();initial=runtime.read(folder/'state.json');output=folder.parent
        if initial['flow']!=runtime.flow.expand_spoke_layouts(definition):raise ValueError('Run does not use the current surface demo flow')
    else:
        output=root/'runs'/datetime.now().strftime('steering-surface-demo-%Y%m%d-%H%M%S');output.mkdir(parents=True)
        folder,initial=runtime.start(definition,{'height_bulge_mm':12},output)
    (output/'initial.json').write_text(json.dumps(initial,ensure_ascii=False,indent=2),encoding='utf-8')
    if initial['status']!='check_failed' or initial['check']['id']!='demo-curve-length':
        raise RuntimeError('Expected demo curve length failure: '+str(initial.get('error',initial.get('check',initial['status']))))
    retained={key:initial['outputs'][key] for key in ['basis','environment_blank_part','baffle_part','platform_part','rim_first_part','rim_second_part']}
    state=runtime.resume(folder,initial['revision'],{'height_bulge_mm':6})
    (output/'resumed.json').write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
    if state['status']!='completed':raise RuntimeError(str(state.get('error',state.get('check',state['status']))))
    assert state['flow_signature']==initial['flow_signature']
    assert all(state['outputs'][key]==value and runtime.digest(folder/value['file'])==value['sha256'] for key,value in retained.items())
    assert state['recovery']['execute']==['spoke_layout_side_1','spoke_slot_tool','environment','rim_bridge','spoke_layout_side_1_cut','rim','spoke_layout','rim_mirror','union','clearance','domains','publications']
    import win32com.client
    app=win32com.client.GetActiveObject('CATIA.Application')
    model=folder/state['outputs']['published_skeleton']['file'];doc=app.Documents.Open(str(model))
    try:
        part=doc.Part
        volume=doc.GetWorkbench('SPAWorkbench').GetMeasurable(doc.Product.Publications.Item('SkeletonSolid').Valuation).Volume*1e9
        assert abs(volume-state['outputs']['skeleton_part']['measurements']['volume_mm3'])<1e-6
        for name in ['B60_CloseSurface_4','B60_CloseSurface_5','B60_Join_4','B60_Join_5','Subtract_tool','B60_StageMirror']:
            assert part.FindObjectByName(name).Name==name
        for connection in ['4','5']:
            for i in range(1,7):assert part.FindObjectByName('B60_Fill_'+connection+'_'+str(i)).Name
        for i in range(2):
            control=part.FindObjectByName('B60_DemoControl_'+str(i)+'_0')
            assert abs(control.Z.Value-6)<1e-6
            assert abs(control.X.Value)<1e-6 and abs(control.Y.Value)<1e-6
        publications.prepare_display(doc);app.Visible=True
        viewer=app.ActiveWindow.ActiveViewer;view=viewer.Viewpoint3D
        view.PutSightDirection((-1.0,-1.0,-0.8));view.PutUpDirection((0.0,0.0,1.0))
        viewer.Viewpoint3D=view;viewer.Reframe();viewer.Update()
    except Exception:
        doc.Close();raise
    report={'passed':True,'fixture_only':True,'run_directory':str(folder),'model_file':str(model),
            'initial_height_bulge_mm':12,'updated_height_bulge_mm':6,'curve_direction':'design_frame_Z','in_plane_control_offsets_zero':True,'initial_guide_length_mm':initial['check']['actual'],
            'updated_guide_length_mm':state['outputs']['spoke_layout_side_1_part']['measurements']['guide_length_mm'],
            'fixed_maximum_guide_length_mm':380,'volume_mm3':volume,'native_fills':12,'native_close_surfaces':2,
            'removed_volume_mm3':state['outputs']['spoke_layout_side_1_cut_part']['measurements']['removed_volume_mm3'],
            'step_solid_count':state['outputs']['step_evidence']['measurements']['step_solid_count'],
            'minimum_distance_mm':state['outputs']['clearance_report']['measurements']['minimum_distance_mm'],
            'recovery':state['recovery'],'retained_assets_unchanged':True,'reopened_matches':True,'model_kept_open':True,
            'ds_status':state['ds_status']}
    (output/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
