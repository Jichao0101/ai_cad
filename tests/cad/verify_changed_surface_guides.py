"""真实A面独立缩放副本上的引导构造/改参/保存重开；仅技术形变测试。"""
import argparse
import copy
import json
import math
from datetime import datetime
from pathlib import Path

from ai_cad import cad_session, input_catalog
from ai_cad.server import _service_instance
from ai_cad.guide_chain import match_edge
from ai_cad.steering_wheel import design_inputs, flow, rim_guides
from ai_cad.steering_wheel.runtime import digest


def main():
    import pythoncom
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', required=True, type=int)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    definition = json.loads((root/'src/ai_cad/steering_wheel/workflows/reference_rim_guides_flow.json').read_text(encoding='utf-8'))
    source = definition['external_objects']['design_source']
    parameters = flow.resolve(next(s for s in definition['steps'] if s['operation']=='rim_guides')['parameters'], {'guide_extension_mm': 5})
    folder = root/'runs'/datetime.now().strftime('changed-surface-guides-%Y%m%d-%H%M%S')
    folder.mkdir()
    report = {'scope': '1.01 uniform scale of isolated A surface; test oracle transforms known guide selectors; not autonomous new topology adaptation or DS acceptance',
              'ratio': 1.01, 'source_sha256': digest(Path(source['path'])), 'passed': False,
              'interface_reference': 'https://catiadesign.org/_doc/V5Automation/generated/interfaces/GSMInterfaces/interface_HybridShapeFactory_27734.htm'}
    print(str(folder), flush=True)
    with _service_instance():
        pythoncom.CoInitialize()
        try:
            app = cad_session.bound_connector({'pid': args.pid})()
            original = app.Documents.NewFrom(source['path'])
            document = app.Documents.Add('Part')
            try:
                design_inputs.create({'source': original}, document,
                                     {'A面': {'source':'source', 'object_path':source['objects']['A面']}},
                                     {'A面':'surface'})
            finally:
                original.Close()
            part = document.Part
            support = part.HybridBodies.Item(design_inputs.CONTAINER)
            factory = part.HybridShapeFactory
            center = factory.AddNewPointCoord(0, 0, 0)
            support.AppendHybridShape(center); part.UpdateObject(center)
            scaled = factory.AddNewHybridScaling(part.CreateReferenceFromObject(support.HybridShapes.Item('A面')),
                                                part.CreateReferenceFromObject(center), 1.01)
            scaled.Name = 'ScaledA'
            support.AppendHybridShape(scaled); part.UpdateObject(scaled)
            parameters['surface_path'][-1]['name'] = 'ScaledA'
            measured = input_catalog.surface_edges(document, parameters['surface_path'])
            report['candidate_count'] = len(measured)
            # 形变公式仅作本测试的选区真值；生产流程仍采用当前输入确认的选择。
            for spec in parameters['guides'].values():
                current = []
                for edge in spec['edges']:
                    oracle = {'length_mm': edge['length_mm']*1.01,
                              'samples_mm': [value*1.01 for value in edge['samples_mm']]}
                    match = measured[match_edge(oracle, measured)]
                    current.append({key: match[key] for key in ('length_mm','samples_mm')})
                spec['edges'] = current
            report['parameters'] = copy.deepcopy(parameters)
            print('Scaled current edges matched; constructing guides', flush=True)
            report['initial'] = rim_guides.create(document, parameters)
            shapes = part.HybridBodies.Item(rim_guides.CONTAINER).HybridShapes
            for name in ('twelve','six'):
                shapes.Item(name+'_Extended').SetLengthD(1, 6.0)
                parameters['guides'][name]['extension']['length_mm'] = 6.0
            part.Update()
            report['updated'] = rim_guides.measure(document, parameters)
            for name in ('twelve','six'):
                delta = report['updated']['guides'][name]['trimmed_length_mm'] - report['initial']['guides'][name]['trimmed_length_mm']
                if abs(delta-0.6) > 0.001: raise ValueError('Unexpected extension response')
            if abs(report['updated']['guides']['nine']['trimmed_length_mm']-report['initial']['guides']['nine']['trimmed_length_mm']) > 1e-6:
                raise ValueError('Unrelated nine guide changed')
            target = folder/'ChangedSurfaceGuides.CATPart'
            document.SaveAs(str(target)); document.Close()
            document = app.Documents.Open(str(target))
            report['reopened'] = rim_guides.measure(document, parameters)
            for name in parameters['guides']:
                for field in ('raw_length_mm','trimmed_length_mm'):
                    if not math.isclose(report['reopened']['guides'][name][field],report['updated']['guides'][name][field],abs_tol=1e-6,rel_tol=0):
                        raise ValueError('Saved geometry differs')
            report['file'] = {'path':str(target), 'sha256':digest(target)}
            report['source_unchanged'] = digest(Path(source['path'])) == report['source_sha256']
            if not report['source_unchanged']: raise ValueError('Original source changed')
            report['passed'] = True
            document.Activate(); app.ActiveWindow.ActiveViewer.Reframe()
        except Exception as error:
            report['error'] = repr(error)
            raise
        finally:
            (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            pythoncom.CoUninitialize()
            print(json.dumps({'report':str(folder/'result.json'),'passed':report['passed']},ensure_ascii=False),flush=True)


if __name__ == '__main__': main()
