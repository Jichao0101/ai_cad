"""从已验证的新建轮圈接入辐板三步骤；仅用于显式真实CAD验证。"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
from ai_cad import cad_session
from ai_cad.steering_wheel import cad_execution, cad_frame, checks


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    app=cad_session.connect()
    assert len(cad_session.application_processes(app.FullName))==1
    source=args.input.resolve();folder=args.output.resolve();folder.mkdir(parents=True,exist_ok=False)
    definition=json.loads((Path(cad_execution.__file__).parent/'workflows/reference_armature_flow.json').read_text(encoding='utf-8'))
    specification=copy.deepcopy(definition['steps'][0]['parameters'])
    specification.pop('plane_reference');specification.pop('frame')
    specification['upstream_bindings']={'axis_path':[{'collection':'AxisSystems','name':'B10_AssociativeAxis'}],
        'surface_path':[{'collection':'HybridBodies','name':'B00_DesignInputs'},{'collection':'HybridShapes','name':'A面'}]}
    assembly={'upstream_bindings':{'rim_path':[{'collection':'Bodies','name':'B40_Rim'}],'mirror_name':'RimXOZMirror'}}
    original_hash=hashlib.sha256(source.read_bytes()).hexdigest()
    report={'passed':False,'source':str(source),'source_sha256':original_hash,'steps':[]}
    try:
        for step,parameters in zip(definition['steps'][:3],[specification,specification,assembly]):
            output,measured=cad_execution.execute(folder,step,parameters,{'source':{'file':str(source)}},folder/(step['id']+'.CATPart'))
            assert all(item['passed'] for item in checks.evaluate(step, measured))
            doc=app.Documents.Open(str(output));part=doc.Part
            try:
                sketch=part.HybridBodies.Item('工作界面').HybridBodies.Item('2.辐板结构创建').HybridSketches.Item('辐板草绘面')
                assert all(sketch.Constraints.Item(i).Status==0 for i in range(1,sketch.Constraints.Count+1))
                entry={'step':step['id'],'file':str(output),'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'measured':measured,'frame':cad_frame.read(sketch),'saved':bool(doc.Saved)}
                if step['id']!='baffle_profile':
                    body=part.Bodies.Item('辐板') if step['id']=='baffle_solid' else part.MainBody
                    actual=doc.GetWorkbench('SPAWorkbench').GetMeasurable(part.CreateReferenceFromObject(body))
                    entry['reopened_volume_mm3']=actual.Volume*1e9
                    assert abs(entry['reopened_volume_mm3']-measured['volume_mm3'])<1e-6
                    assert part.IsUpToDate(body)
                report['steps'].append(entry)
                if step['id']=='baffle_assembly':doc.Activate();app.ActiveWindow.ActiveViewer.Reframe()
            finally:
                if step['id']!='baffle_assembly':doc.Close()
            source=output
        assert hashlib.sha256(args.input.resolve().read_bytes()).hexdigest()==original_hash
        report['passed']=True
    except Exception as error:
        report['error']=str(error)
        raise
    finally:
        (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
