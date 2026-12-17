"""复用已验证的受控缩放辐板产物，验证当前源边端点关联；不作为完整流程验收。"""
import argparse
import copy
import json
from datetime import datetime
from pathlib import Path

from ai_cad import cad_session
from ai_cad.server import _service_instance
from ai_cad.steering_wheel import flow, reference_spoke, checks
from ai_cad.steering_wheel.runtime import digest


def main():
    import pythoncom
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--prior-result', type=Path, required=True)
    parser.add_argument('--scale', type=float, required=True, help='Only the known technical input transformation')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    previous = json.loads(args.prior_result.read_text(encoding='utf-8'))
    state = previous['task']['state']
    step = next(s for s in state['flow']['steps'] if s['id']=='baffle_assembly')
    output = state['outputs'][step['output']]
    source = Path(previous['task']['runtime_root'])/state['run_id']/output['file']
    if digest(source) != output['sha256']:
        raise ValueError('Prior validated baffle artifact changed')
    definition = json.loads((root/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
    parameters = flow.resolve(next(s for s in definition['steps'] if s['id']=='spoke_locators')['parameters'], state['parameters'])
    # 仅测试选区真值按输入形变变换；所有设计间距、厚度和角度保持登记值。
    for group, key in [('middle','boundary'),('baffle','boundary_sources')]:
        for edge in parameters[group][key]['source_edge_bindings']:
            edge['length_mm'] *= args.scale
            edge['samples_mm'] = [v*args.scale for v in edge['samples_mm']]
    folder = root/'runs'/datetime.now().strftime('changed-spoke-locators-%Y%m%d-%H%M%S')
    folder.mkdir()
    report = {'scope':'Controlled scaled input locator integration only; known transformation supplies test selections; no DS or full workflow acceptance',
              'source':str(source),'source_sha256':output['sha256'], 'parameters':copy.deepcopy(parameters),
              'passed':False,'stages':[]}
    target = folder/'ChangedLocators.CATPart'
    print(str(folder), flush=True)
    with _service_instance():
        pythoncom.CoInitialize()
        try:
            app = cad_session.bound_connector({'pid':args.pid})()
            doc = app.Documents.NewFrom(str(source))
            doc.SaveAs(str(target))
            reference_spoke.prepare_baffle_interface(doc,state['parameters']['baffle_width_mm'])
            operations = [
                ('middle_blank',reference_spoke.create_middle_blank,parameters['middle'],'辐条中间段'),
                ('middle_cut',reference_spoke.create_middle_cut,parameters['middle']['boundary'],'辐条中间段'),
                ('middle_draft',reference_spoke.create_middle_draft,parameters['middle'],'辐条中间段'),
                ('baffle_blank',reference_spoke.create_baffle_blank,parameters['baffle'],'辐条辐板段'),
                ('baffle_cut',reference_spoke.create_baffle_cut,parameters['baffle']['boundary_sources'],'辐条辐板段'),
                ('baffle_draft',reference_spoke.create_baffle_draft,parameters['baffle'],'辐条辐板段'),
                ('rim_blank',reference_spoke.create_rim_blank,parameters['rim'],'辐条轮圈段'),
                ('rim_cut',reference_spoke.create_rim_cut,parameters['rim']['boundary'],'辐条轮圈段'),
                ('rim_draft',reference_spoke.create_rim_draft,parameters['rim']['draft'],'辐条轮圈段')]
            for name, operation, spec, body_name in operations:
                report['active_stage'] = name
                operation(doc,spec)
                doc.Part.Update()
                body = doc.Part.Bodies.Item(body_name)
                volume = doc.GetWorkbench('SPAWorkbench').GetMeasurable(doc.Part.CreateReferenceFromObject(body)).Volume*1e9
                if volume <= 0 or not doc.Part.IsUpToDate(body):
                    raise ValueError('Invalid locator result: '+name)
                doc.Save()
                report['stages'].append({'stage':name,'volume_mm3':volume})
                (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
                print(json.dumps(report['stages'][-1]),flush=True)
            report['draft_readback'] = reference_spoke.measure_locator_drafts(doc, parameters)
            locator_step = next(s for s in definition['steps'] if s['id']=='spoke_locators')
            report['checks'] = checks.evaluate(locator_step, {'up_to_date':1, **report['draft_readback']})
            if not all(item['passed'] for item in report['checks']):
                raise ValueError('Locator draft readback failed registered checks')
            doc.Close()
            doc = app.Documents.Open(str(target))
            report['reopened'] = {}
            for name, _, _, body_name in operations[2::3]:
                body = doc.Part.Bodies.Item(body_name)
                volume = doc.GetWorkbench('SPAWorkbench').GetMeasurable(doc.Part.CreateReferenceFromObject(body)).Volume*1e9
                expected = next(s['volume_mm3'] for s in report['stages'] if s['stage']==name)
                if abs(volume-expected)>1e-6:
                    raise ValueError('Saved locator volume changed: '+name)
                report['reopened'][name] = volume
            report['sha256'] = digest(target)
            report['reopened_drafts'] = reference_spoke.measure_locator_drafts(doc, parameters)
            if report['reopened_drafts'] != report['draft_readback']:
                raise ValueError('Saved locator draft angles changed')
            report['passed'] = True
            doc.Activate();app.ActiveWindow.ActiveViewer.Reframe()
        except Exception as error:
            report['error'] = type(error).__name__+': '+str(error)
            raise
        finally:
            report['source_unchanged'] = digest(source)==output['sha256']
            (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            pythoncom.CoUninitialize()
            print(json.dumps({'report':str(folder/'result.json'),'passed':report['passed']}),flush=True)


if __name__=='__main__':
    main()
