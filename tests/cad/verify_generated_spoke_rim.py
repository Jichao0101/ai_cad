"""在本运行中间段输出上继续构造轮圈侧定位段。"""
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
    specification=copy.deepcopy(next(s for s in flow['steps'] if s['id']=='spoke_locators')['parameters']['rim'])
    axis=[{'collection':'AxisSystems','name':'B10_AssociativeAxis'}]
    guide=[{'collection':'HybridBodies','name':'B30_RimGuides'},{'collection':'HybridShapes','name':'nine_Trimmed'}]
    for spec,axes in [(specification,['y','z']),(specification['boundary'],['y','-x'])]:
        spec.pop('frame');spec.pop('plane_reference');spec['support_binding']={'axis_path':axis,'frame_axes':axes}
    specification.pop('source_profile_reports');specification.pop('guide')
    specification['source_profile_path']=[{'collection':'HybridBodies','name':'B30_Section9'},{'collection':'HybridSketches','name':'Section9Offset'}]
    specification['profile_lines']={'upper_outer':'Section9_直线.6','lower_outer':'Section9_直线.7','inner':'Section9_直线.9','top':'Section9_直线.5','bottom':'Section9_直线.8'}
    specification['guide_path']=guide
    specification['draft'].pop('pulling_direction');specification['draft'].update(axis_path=axis,guide_path=guide)
    (folder/'specification.json').write_text(json.dumps(specification,ensure_ascii=False,indent=2),encoding='utf-8')
    source=args.input.resolve();original_hash=hashlib.sha256(source.read_bytes()).hexdigest();output=folder/'Rim.CATPart';shutil.copyfile(source,output)
    app=cad_session.connect();assert len(cad_session.application_processes(app.FullName))==1
    report={'passed':False,'source':str(source),'source_sha256':original_hash,'stages':[]}
    def volume(doc,name):
        return doc.GetWorkbench('SPAWorkbench').GetMeasurable(doc.Part.CreateReferenceFromObject(doc.Part.Bodies.Item(name))).Volume*1e9
    try:
        doc=app.Documents.Open(str(output));assert Path(doc.FullName).resolve()==output
        middle_before=volume(doc,'辐条中间段')
        for name,operation,spec in [('blank',reference_spoke.create_rim_blank,specification),('cut',reference_spoke.create_rim_cut,specification['boundary']),('draft',reference_spoke.create_rim_draft,specification['draft'])]:
            operation(doc,spec);doc.Part.Update();value=volume(doc,'辐条轮圈段')
            assert value>0 and doc.Part.IsUpToDate(doc.Part.Bodies.Item('辐条轮圈段'))
            report['stages'].append({'stage':name,'volume_mm3':value});doc.Save()
            (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        before=report['stages'][-1]['volume_mm3'];doc.Close();doc=app.Documents.Open(str(output))
        report['reopened_volume_mm3']=volume(doc,'辐条轮圈段');assert abs(report['reopened_volume_mm3']-before)<1e-6
        assert abs(volume(doc,'辐条中间段')-middle_before)<1e-6
        report['middle_unchanged']=True
        support=doc.Part.HybridBodies.Item('工作界面').HybridBodies.Item('4.辐条结构创建')
        report['frames']={name:cad_frame.read(support.HybridSketches.Item(name)) for name in ['轮圈段草绘图','轮圈段边界草绘图']}
        report['sha256']=hashlib.sha256(output.read_bytes()).hexdigest();assert hashlib.sha256(source.read_bytes()).hexdigest()==original_hash
        report['passed']=True;doc.Activate();app.ActiveWindow.ActiveViewer.Reframe()
    except Exception as error:
        report['error']=str(error);raise
    finally:
        (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
