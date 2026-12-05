"""显式验证本运行基准后的真实轮圈引导；不创建简单截面代替复杂截面。"""
import argparse
import copy
import json
import math
from datetime import datetime
from pathlib import Path

from ai_cad import cad_session
from ai_cad.steering_wheel import rim_guides,flow


def main():
    import win32com.client
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--document',required=True)
    parser.add_argument('--reference-report',type=Path,required=True)
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[2]
    reference=json.loads(args.reference_report.read_text(encoding='utf-8'))
    definition=json.loads((root/'src/ai_cad/steering_wheel/workflows/reference_rim_guides_flow.json').read_text(encoding='utf-8'))
    assert reference['source_sha256']==definition['external_objects']['design_source']['sha256']
    parameters=flow.resolve(definition['steps'][-1]['parameters'],{'guide_extension_mm':5})
    app=win32com.client.GetActiveObject('CATIA.Application')
    assert len(cad_session.application_processes(app.FullName))==1
    doc=app.Documents.Item(args.document)
    assert doc.Part.HybridBodies.Count==4 and doc.Part.AxisSystems.Count==1 and doc.Part.MainBody.Shapes.Count==0
    assert doc.Part.HybridBodies.Item('B00_DesignInputs').HybridShapes.Count==6
    folder=root/'runs'/datetime.now().strftime('rim-guides-%Y%m%d-%H%M%S')
    folder.mkdir(parents=True)
    report={'document':doc.Name,'source_sha256':reference['source_sha256'],'scope':'same-run A surface and basis; no inherited guide features',
            'save_reopen':'pending','ds_status':'not_evaluated'}
    alerts=app.DisplayFileAlerts
    app.DisplayFileAlerts=False
    changed_parameters=False
    try:
        doc.Activate()
        report['initial']=rim_guides.create(doc,parameters)
        report['source_comparison']={}
        for role,clock in [('twelve','12'),('nine','9'),('six','6')]:
            expected=next(x for x in reference['other_features'] if x['name']==clock+'点位置引导线（分割后）')
            actual=report['initial']['guides'][role]
            distance=max(math.dist(actual['samples_mm'][i:i+3],expected['samples_mm'][i:i+3]) for i in (0,3,6))
            length_error=abs(actual['trimmed_length_mm']-expected['length_mm'])
            report['source_comparison'][role]={'point_error_mm':distance,'length_error_mm':length_error}
            assert distance<.001 and length_error<.001
        shapes=doc.Part.HybridBodies.Item(rim_guides.CONTAINER).HybridShapes
        count=shapes.Count
        variant=copy.deepcopy(parameters)
        changed_parameters=True
        for role in ['twelve','six']:
            shapes.Item(role+'_Extended').SetLengthD(1,6.0)
            variant['guides'][role]['extension']['length_mm']=6.0
        doc.Part.Update()
        report['updated']=rim_guides.measure(doc,variant)
        assert abs(report['updated']['guides']['nine']['trimmed_length_mm']-report['initial']['guides']['nine']['trimmed_length_mm'])<1e-6
        for role in ['twelve','six']:
            assert abs(report['updated']['guides'][role]['trimmed_length_mm']-report['initial']['guides'][role]['trimmed_length_mm']-.6)<.001
        assert shapes.Count==count
        shapes.Item('nine_Cut1').Ratio.Value=.25
        variant['guides']['nine']['cuts'][0]['ratio']=.25
        doc.Part.Update()
        report['ratio_updated']=rim_guides.measure(doc,variant)
        nine=report['ratio_updated']['guides']['nine']
        assert abs(nine['trimmed_length_mm']-.55*nine['raw_length_mm'])<.001
        for role in ['twelve','six']:
            assert abs(report['ratio_updated']['guides'][role]['trimmed_length_mm']-report['updated']['guides'][role]['trimmed_length_mm'])<1e-6
        report['creation_and_update_passed']=True
        report['feature_count']=count
    except Exception as error:
        report['error']=str(error)
        raise
    finally:
        try:
            if changed_parameters:
                shapes=doc.Part.HybridBodies.Item(rim_guides.CONTAINER).HybridShapes
                for role in ['twelve','six']:shapes.Item(role+'_Extended').SetLengthD(1,5.0)
                shapes.Item('nine_Cut1').Ratio.Value=.2
                doc.Part.Update()
                report['restored']=rim_guides.measure(doc,parameters)
        except Exception as error:
            report['restore_error']=str(error)
            report['creation_and_update_passed']=False
            raise
        finally:
            app.DisplayFileAlerts=alerts
            (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            print(str(folder/'result.json'),flush=True)
            doc.Activate()


if __name__=='__main__':main()
