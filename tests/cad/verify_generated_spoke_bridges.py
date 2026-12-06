"""从生成定位段创建两组曲面桥接并组合骨架，保留阶段失败证据。"""
import argparse, copy, hashlib, json, shutil
from pathlib import Path
from ai_cad import cad_session
from ai_cad.steering_wheel import reference_spoke, reference_spoke_bridges


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();folder=args.output.resolve();folder.mkdir(parents=True,exist_ok=False)
    flow=json.loads((Path(__file__).resolve().parents[2]/'archive/steering_workflows/reference_armature_flow.json').read_text(encoding='utf-8'))
    groups=copy.deepcopy(next(s for s in flow['steps'] if s['id']=='spoke_bridges')['parameters']['groups'])
    groups[0]['splines'][0]['points'][0]['tension']=flow['parameters']['first_spline_start_tension']['default']
    (folder/'specification.json').write_text(json.dumps(groups,ensure_ascii=False,indent=2),encoding='utf-8')
    source=args.input.resolve();source_hash=hashlib.sha256(source.read_bytes()).hexdigest();output=folder/'Bridges.CATPart';shutil.copyfile(source,output)
    app=cad_session.connect();assert len(cad_session.application_processes(app.FullName))==1
    report={'passed':False,'source':str(source),'source_sha256':source_hash,'stages':[]}
    def record(stage,**values):
        report['stages'].append({'stage':stage,**values});(folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    def volume(doc,body):return doc.GetWorkbench('SPAWorkbench').GetMeasurable(doc.Part.CreateReferenceFromObject(body)).Volume*1e9
    try:
        doc=app.Documents.Open(str(output));assert Path(doc.FullName).resolve()==output
        for group in groups:
            reference_spoke_bridges.create_splines(doc,group);doc.Save();record(group['name']+':splines')
            reference_spoke_bridges.create_fills(doc,group);doc.Save();record(group['name']+':fills')
            body=reference_spoke_bridges.close_bridge(doc,group);doc.Part.Update();value=volume(doc,body);assert value>0 and doc.Part.IsUpToDate(body)
            doc.Save();record(group['name']+':solid',volume_mm3=value)
        reference_spoke.assemble_spokes(doc);doc.Part.Update();value=volume(doc,doc.Part.MainBody)
        assert value>0 and doc.Part.IsUpToDate(doc.Part.MainBody)
        doc.Save();record('assembly',volume_mm3=value);doc.Close();doc=app.Documents.Open(str(output))
        report['reopened_volume_mm3']=volume(doc,doc.Part.MainBody);assert abs(report['reopened_volume_mm3']-value)<1e-6
        assert hashlib.sha256(source.read_bytes()).hexdigest()==source_hash
        report['sha256']=hashlib.sha256(output.read_bytes()).hexdigest();report['passed']=True
        doc.Activate();app.ActiveWindow.ActiveViewer.Reframe()
    except Exception as error:report['error']=str(error);raise
    finally:
        (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
