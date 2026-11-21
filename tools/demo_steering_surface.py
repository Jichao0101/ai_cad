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
        # 从保存重开的原生样条采样，分别核对平面收窄与单次高度隆起。
        import pythoncom
        basis=runtime.read(folder/state['outputs']['basis']['file'])
        sample_set=part.HybridBodies.Add();sample_set.Name='DemoVerificationSamples'
        samples=[];planar_deviations=[]
        for segment in range(2):
            segment_samples=[]
            for fraction in [0,.25,.5,.75,1]:
                positions=[]
                for edge in [0,1]:
                    curve=part.FindObjectByName('B60_DemoSpline_'+str(segment)+'_'+str(edge))
                    point=part.HybridShapeFactory.AddNewPointOnCurveFromPercent(part.CreateReferenceFromObject(curve),fraction,False)
                    sample_set.AppendHybridShape(point);part.Update()
                    measured=doc.GetWorkbench('SPAWorkbench').GetMeasurable(part.CreateReferenceFromObject(point))
                    values=win32com.client.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[0.0]*3)
                    measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames('GetPoint'),0,1,0,values)
                    delta=[a-b for a,b in zip(values.value,basis['origin_mm'])]
                    positions.append([sum(a*b for a,b in zip(delta,basis[key])) for key in ['x','y','z']])
                left,right=positions
                segment_samples.append({'y_mm':(left[1]+right[1])/2,'width_mm':right[0]-left[0],
                                        'center_height_mm':(left[2]+right[2])/2+state['parameters']['thickness_mm']/2})
            start,end=segment_samples[0],segment_samples[-1]
            for sample in segment_samples[1:-1]:
                t=(sample['y_mm']-start['y_mm'])/(end['y_mm']-start['y_mm'])
                planar_deviations.append(abs(sample['width_mm']-(start['width_mm']+t*(end['width_mm']-start['width_mm']))))
            samples.extend(segment_samples if segment==0 else segment_samples[1:])
        widths=[s['width_mm'] for s in samples];heights=[s['center_height_mm'] for s in samples]
        assert max(abs(a-b) for a,b in zip([widths[0],widths[4],widths[-1]],[16,18,20]))<1e-6
        assert all(a<=b+1e-6 for a,b in zip(widths,widths[1:]))
        assert max(abs(a-b) for a,b in zip([heights[0],heights[4],heights[-1]],[0,6,0]))<1e-6
        assert all(a<=b+1e-6 for a,b in zip(heights[:4],heights[1:5]))
        assert all(a>=b-1e-6 for a,b in zip(heights[4:-1],heights[5:]))
        assert max(planar_deviations)>1e-4, 'Planar silhouette is only a straight taper'
        publications.prepare_display(doc);app.Visible=True
        viewer=app.ActiveWindow.ActiveViewer;view=viewer.Viewpoint3D
        view.PutSightDirection((-1.0,-1.0,-0.8));view.PutUpDirection((0.0,0.0,1.0))
        viewer.Viewpoint3D=view;viewer.Reframe();viewer.Update()
    except Exception:
        doc.Close();raise
    report={'passed':True,'fixture_only':True,'run_directory':str(folder),'model_file':str(model),
            'initial_height_bulge_mm':12,'updated_height_bulge_mm':6,'shape':'outer_to_inner_taper_with_single_Z_crest','native_curve_samples':samples,'maximum_planar_taper_deviation_mm':max(planar_deviations),'initial_guide_length_mm':initial['check']['actual'],
            'updated_guide_length_mm':state['outputs']['spoke_layout_side_1_part']['measurements']['guide_length_mm'],
            'fixed_maximum_guide_length_mm':355,'volume_mm3':volume,'native_fills':12,'native_close_surfaces':2,
            'removed_volume_mm3':state['outputs']['spoke_layout_side_1_cut_part']['measurements']['removed_volume_mm3'],
            'step_solid_count':state['outputs']['step_evidence']['measurements']['step_solid_count'],
            'minimum_distance_mm':state['outputs']['clearance_report']['measurements']['minimum_distance_mm'],
            'recovery':state['recovery'],'retained_assets_unchanged':True,'reopened_matches':True,'model_kept_open':True,
            'ds_status':state['ds_status']}
    (output/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
