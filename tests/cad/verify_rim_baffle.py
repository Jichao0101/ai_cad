"""从已验证的新建轮圈接入辐板三步骤；仅用于显式真实CAD验证。"""
import argparse
import shutil
import hashlib
import json
import uuid
from pathlib import Path
from ai_cad import cad_session
from ai_cad.steering_wheel import cad_execution, cad_frame, checks, flow


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--thickness-mm',type=float,default=8.4)
    args=parser.parse_args()
    app=cad_session.connect()
    assert len(cad_session.application_processes(app.FullName))==1
    source=args.input.resolve();folder=args.output.resolve();folder.mkdir(parents=True,exist_ok=False)
    definition=json.loads((Path(cad_execution.__file__).parent/'workflows/reference_rim_baffle_flow.json').read_text(encoding='utf-8'))
    steps=definition['steps'][-3:]
    values={key:spec['default'] for key,spec in definition['parameters'].items()}
    values['baffle_thickness_mm']=args.thickness_mm
    original_hash=hashlib.sha256(source.read_bytes()).hexdigest()
    report={'passed':False,'source':str(source),'source_sha256':original_hash,'steps':[]}
    try:
        local = folder/'rim-input.CATPart'
        shutil.copyfile(source, local)
        source = local
        expected = original_hash
        for step in steps:
            parameters=flow.resolve(step['parameters'],values)
            output,measured=cad_execution.execute(folder,step,parameters,{'source':{'file':source.name,'sha256':expected}},folder/(step['id']+'-'+uuid.uuid4().hex+'.CATPart'))
            assert all(item['passed'] for item in checks.evaluate(step, measured))
            doc=app.Documents.Open(str(output));part=doc.Part
            try:
                sketch=part.HybridBodies.Item('工作界面').HybridBodies.Item('2.辐板结构创建').HybridSketches.Item('辐板草绘面')
                assert all(sketch.Constraints.Item(i).Status==0 for i in range(1,sketch.Constraints.Count+1))
                entry={'step':step['id'],'file':str(output),'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'measured':measured,'frame':cad_frame.read(sketch),'saved':bool(doc.Saved)}
                plane=part.HybridBodies.Item('工作界面').HybridBodies.Item('2.辐板结构创建').HybridShapes.Item('辐板中性面')
                entry['thickness_mm']=part.Parameters.Item('AiCad_BaffleThickness').Value
                entry['neutral_offset_mm']=plane.Offset.Value
                entry['bottom_reserved_thickness_mm']=part.Parameters.Item('AiCad_BaffleBottomReserve').Value
                assert abs(entry['neutral_offset_mm']-(3+args.thickness_mm/2))<1e-9
                assert abs(entry['thickness_mm']-args.thickness_mm)<1e-9
                if step['id']=='baffle_solid':
                    pad=part.Bodies.Item('辐板').Shapes.Item('凸台.1')
                    entry['half_thickness_mm']=pad.FirstLimit.Dimension.Value
                    assert pad.IsSymmetric and abs(entry['half_thickness_mm']-args.thickness_mm/2)<1e-9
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
            expected=entry['sha256']
        assert hashlib.sha256(args.input.resolve().read_bytes()).hexdigest()==original_hash
        report['passed']=True
    except Exception as error:
        report['error']=str(error)
        raise
    finally:
        (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
