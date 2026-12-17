"""在本运行两定位段输出上更新辐板并构造辐板侧定位段。"""
import argparse, copy, hashlib, json, shutil
from pathlib import Path
from ai_cad import cad_session
from ai_cad.steering_wheel import reference_spoke, cad_frame


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();folder=args.output.resolve();folder.mkdir(parents=True,exist_ok=False)
    flow=json.loads((Path(__file__).resolve().parents[2]/'archive/steering_workflows/reference_armature_flow.json').read_text(encoding='utf-8'))
    parameters=next(s for s in flow['steps'] if s['id']=='spoke_locators')['parameters']
    specification=copy.deepcopy(parameters['baffle'])
    axis=[{'collection':'AxisSystems','name':'B10_AssociativeAxis'}]
    for spec,axes in [(specification,['y','z']),(specification['boundary_sources'],['y','-x'])]:
        spec.pop('frame');spec.pop('plane_reference');spec['support_binding']={'axis_path':axis,'frame_axes':axes}
    boundary=specification['boundary_sources'];boundary.pop('a_face_pairs')
    boundary['source_edge_bindings']=json.loads((Path(__file__).parent/'fixtures/baffle_source_edges.json').read_text(encoding='utf-8'))['source_edge_bindings']
    boundary['source_profile_path']=[{'collection':'HybridBodies','name':'工作界面'},{'collection':'HybridBodies','name':'2.辐板结构创建'},{'collection':'HybridSketches','name':'辐板草绘面'}]
    boundary['surface_path']=[{'collection':'HybridBodies','name':'B00_DesignInputs'},{'collection':'HybridShapes','name':'A面'}]
    specification['draft'].pop('pulling_direction')
    specification['draft']['extrude_direction_path']=[{'collection':'HybridBodies','name':'B10_AssociativeOrigin'},{'collection':'HybridShapes','name':'AuxiliaryPlane'}]
    (folder/'specification.json').write_text(json.dumps(specification,ensure_ascii=False,indent=2),encoding='utf-8')
    source=args.input.resolve();original_hash=hashlib.sha256(source.read_bytes()).hexdigest();output=folder/'Baffle.CATPart';shutil.copyfile(source,output)
    app=cad_session.connect();assert len(cad_session.application_processes(app.FullName))==1
    report={'passed':False,'source':str(source),'source_sha256':original_hash,'stages':[]}
    def volume(doc,name):
        return doc.GetWorkbench('SPAWorkbench').GetMeasurable(doc.Part.CreateReferenceFromObject(doc.Part.Bodies.Item(name))).Volume*1e9
    try:
        doc=app.Documents.Open(str(output));assert Path(doc.FullName).resolve()==output
        middle_before=volume(doc,'辐条中间段')
        rim_before=volume(doc,'辐条轮圈段')
        reference_spoke.prepare_baffle_interface(doc,parameters['baffle_width_mm'])
        doc.Save();report['width_updated_mm']=parameters['baffle_width_mm']
        for name,operation,spec in [('blank',reference_spoke.create_baffle_blank,specification),('cut',reference_spoke.create_baffle_cut,specification['boundary_sources']),('draft',reference_spoke.create_baffle_draft,specification)]:
            operation(doc,spec);doc.Part.Update();value=volume(doc,'辐条辐板段')
            assert value>0 and doc.Part.IsUpToDate(doc.Part.Bodies.Item('辐条辐板段'))
            report['stages'].append({'stage':name,'volume_mm3':value});doc.Save()
            (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        before=report['stages'][-1]['volume_mm3'];doc.Close();doc=app.Documents.Open(str(output))
        report['reopened_volume_mm3']=volume(doc,'辐条辐板段');assert abs(report['reopened_volume_mm3']-before)<1e-6
        assert abs(volume(doc,'辐条中间段')-middle_before)<1e-6
        report['middle_unchanged']=True
        assert abs(volume(doc,'辐条轮圈段')-rim_before)<1e-6
        report['rim_locator_unchanged']=True
        support=doc.Part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
        report['frames']={name:cad_frame.read(support.HybridSketches.Item(name)) for name in ['辐板段草绘图','辐板段边界草绘图']}
        report['sha256']=hashlib.sha256(output.read_bytes()).hexdigest();assert hashlib.sha256(source.read_bytes()).hexdigest()==original_hash
        report['passed']=True;doc.Activate();app.ActiveWindow.ActiveViewer.Reframe()
    except Exception as error:
        report['error']=str(error);raise
    finally:
        (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
