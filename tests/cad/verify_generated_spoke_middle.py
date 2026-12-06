"""在本运行轮圈/辐板上验证中间定位段的显式支撑、切除和双侧拔模。"""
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
    specification=copy.deepcopy(parameters['middle'])
    axis=[{'collection':'AxisSystems','name':'B10_AssociativeAxis'}]
    yz=[{'collection':'HybridBodies','name':'B10_AssociativeOrigin'},{'collection':'HybridShapes','name':'AuxiliaryPlane'}]
    for spec,axes in [(specification,['y','z']),(specification['boundary'],['y','-x'])]:
        spec.pop('frame');spec.pop('plane_reference');spec['support_binding']={'axis_path':axis,'frame_axes':axes}
    specification['boundary']['surface_path']=[{'collection':'HybridBodies','name':'B00_DesignInputs'},{'collection':'HybridShapes','name':'A面'}]
    edge_definition=json.loads((Path(__file__).parent/'fixtures/middle_source_edges.json').read_text(encoding='utf-8'))
    specification['boundary'].pop('source_face_pairs')
    specification['boundary']['source_edge_bindings']=edge_definition['source_edge_bindings']
    specification['draft'].pop('extrude_direction_reference');specification['draft'].pop('pulling_direction');specification['draft']['extrude_direction_path']=yz
    (folder/'specification.json').write_text(json.dumps(specification,ensure_ascii=False,indent=2),encoding='utf-8')
    source=args.input.resolve();original_hash=hashlib.sha256(source.read_bytes()).hexdigest();output=folder/'Middle.CATPart';shutil.copyfile(source,output)
    app=cad_session.connect();assert len(cad_session.application_processes(app.FullName))==1
    if any(app.Documents.Item(i).Name==output.name for i in range(1,app.Documents.Count+1)):
        raise ValueError('Close the saved Middle.CATPart validation document before opening a same-lineage copy')
    report={'passed':False,'source':str(source),'source_sha256':original_hash,'stages':[]}
    try:
        doc=app.Documents.Open(str(output));assert Path(doc.FullName).resolve()==output
        for name,operation,spec in [('blank',reference_spoke.create_middle_blank,specification),('cut',reference_spoke.create_middle_cut,specification['boundary']),('draft',reference_spoke.create_middle_draft,specification)]:
            operation(doc,spec);doc.Part.Update();body=doc.Part.Bodies.Item('辐条中间段')
            volume=doc.GetWorkbench('SPAWorkbench').GetMeasurable(doc.Part.CreateReferenceFromObject(body)).Volume*1e9
            assert volume>0 and doc.Part.IsUpToDate(body)
            report['stages'].append({'stage':name,'volume_mm3':volume})
            doc.Save();assert hashlib.sha256(output.read_bytes()).hexdigest()!=original_hash
        before=report['stages'][-1]['volume_mm3'];doc.Close();doc=app.Documents.Open(str(output));body=doc.Part.Bodies.Item('辐条中间段')
        report['reopened_volume_mm3']=doc.GetWorkbench('SPAWorkbench').GetMeasurable(doc.Part.CreateReferenceFromObject(body)).Volume*1e9
        assert abs(report['reopened_volume_mm3']-before)<1e-6
        support=doc.Part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
        report['frames']={name:cad_frame.read(support.HybridSketches.Item(name)) for name in ['中间段草绘图','中间段边界草绘图']}
        report['sha256']=hashlib.sha256(output.read_bytes()).hexdigest();assert hashlib.sha256(source.read_bytes()).hexdigest()==original_hash
        report['passed']=True;doc.Activate();app.ActiveWindow.ActiveViewer.Reframe()
    except Exception as error:
        report['error']=str(error);raise
    finally:
        (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
