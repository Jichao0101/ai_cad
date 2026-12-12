"""B01 standard V5: independent test parts and the panel's input catalogue, no customer acceptance."""
import argparse
import copy
import json
import math
from pathlib import Path
from uuid import uuid4

from ai_cad import cad_session, input_catalog
from ai_cad.input_bindings import compile_design_request
from ai_cad.server import _service_instance
from ai_cad.guide_chain import match_edge
from ai_cad.steering_wheel import runtime
from ai_cad.steering_wheel.inputs import resolve_object


def build(doc, path, variant, cut):
    part = doc.Part
    base = resolve_object(part, path)
    ref = part.CreateReferenceFromObject
    factory = part.HybridShapeFactory
    body = part.HybridBodies.Add()
    body.Name = 'B01_' + variant

    def append(feature, name):
        feature.Name = name
        body.AppendHybridShape(feature)
        part.UpdateObject(feature)
        return ref(feature)

    plane = append(factory.AddNewPlaneEquation(0., 1., 0., cut), 'Cut')
    left = append(factory.AddNewHybridSplit(ref(base), plane, -1), 'NegativeY')
    right = append(factory.AddNewHybridSplit(ref(base), plane, 1), 'PositiveY')
    if variant == 'G3':
        left = append(factory.AddNewAffinity(left, 1., 1.005, 1.), 'OneSideWidth')
    join = factory.AddNewJoin(left, right)
    join.SetSimplify(False)
    append(join, 'TestSurface')
    part.Update()
    return [{'collection': 'HybridBodies', 'name': body.Name},
            {'collection': 'HybridShapes', 'name': join.Name}]


def audit(app, original, folder, variant, report):
    inputs = copy.deepcopy(original)
    binding = inputs['bindings']['A面']
    source = inputs['sources'][binding['source']]
    original_file = Path(source['path'])
    if runtime.digest(original_file) != source['sha256']:
        raise ValueError('Unexpected input version')
    report['original_sha256'] = source['sha256']
    first = inputs['guide_selections']['twelve'][0]
    cut = 0. if variant == 'G3' else first['samples_mm'][4]
    report.update(cut_y_mm=cut, negative_y_ratio=1.005 if variant == 'G3' else 1.,
                  selection_source='Empty selection request, then explicit G2 oracle comparison only')
    target = folder / (variant + '-' + uuid4().hex + '.CATPart')
    doc = app.Documents.NewFrom(str(original_file))
    try:
        path = binding['object_path']
        report['phase'] = 'construct'
        binding['object_path'] = build(doc, path, variant, cut)
        report['phase'] = 'save'
        doc.SaveAs(str(target))
    finally:
        doc.Close()
    if runtime.digest(original_file) != source['sha256']:
        raise ValueError('Original changed')
    source.update(path=str(target), sha256=runtime.digest(target))
    report.update(source=source, phase='reopen_catalogue')
    empty = {k: inputs[k] for k in ('sources', 'bindings')}
    (folder/'empty.json').write_text(json.dumps(empty, ensure_ascii=False, indent=2), encoding='utf8')
    definition = runtime.read(Path(__file__).resolve().parents[2]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
    try:
        compile_design_request(definition, empty)
    except ValueError as problem:
        if '选区' not in str(problem):
            raise
        report['needs_selection'] = str(problem)
    else:
        raise AssertionError('Empty selection unexpectedly accepted')
    catalogue = input_catalog.inspect(app, [str(target)], {**binding, 'source':'source_0', 'sha256':source['sha256']})
    edges = catalogue['surface_edges']['candidates']
    (folder/'edges.json').write_text(json.dumps(edges), encoding='utf8')
    report.update(edges=len(edges), phase='rim_guides', unmatched=[])
    for group, selectors in inputs['guide_selections'].items():
        for i, selector in enumerate(selectors):
            try:
                match_edge(selector, edges)
            except ValueError as problem:
                report['unmatched'].append([group, i, str(problem)])
    if variant == 'G4':
        a = first['samples_mm']
        halves = []
        for side in ('NegativeY', 'PositiveY'):
            side_path = copy.deepcopy(binding['object_path'])
            side_path[-1]['name'] = side
            side_catalogue = input_catalog.inspect(app, [str(target)], {
                **binding, 'object_path':side_path, 'source':'source_0', 'sha256':source['sha256']})
            halves.extend(side_catalogue['surface_edges']['candidates'])
        split_edges = halves
        halves = []
        for i in (0,3):
            matches = [e for e in split_edges if any(
                math.dist(e['samples_mm'][j:j+3], a[i:i+3]) < .001 and
                math.dist(e['samples_mm'][6-j:9-j], a[i+3:i+6]) < .001 for j in (0,6))]
            if len(matches) != 1:
                raise ValueError('Split edge not unique')
            halves.append(matches[0])
        report['split_lengths_mm'] = [e['length_mm'] for e in halves]
        report['original_length_mm'] = first['length_mm']
        if abs(sum(report['split_lengths_mm'])-first['length_mm']) > .001:
            raise ValueError('Unexpected split length')
        joined = [e for e in edges if abs(e['length_mm']-first['length_mm']) < .001 and any(
            math.dist(e['samples_mm'][j:j+3], a[:3]) < .001 and
            math.dist(e['samples_mm'][6-j:9-j], a[6:]) < .001 for j in (0,6))]
        report['joined_candidates'] = joined
        if len(joined) != 1:
            raise ValueError('Joined edge not unique')
        report['sample_shift_mm'] = math.dist(joined[0]['samples_mm'][3:6],a[3:6])
    report['phase'] = 'catalogue_complete'


if __name__ == '__main__':
    import pythoncom
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', required=True, type=int)
    parser.add_argument('--input-request', required=True, type=Path)
    parser.add_argument('--variant', required=True, choices=['G3','G4'])
    args = parser.parse_args()
    folder = Path(__file__).resolve().parents[2]/'runs'/('geometry-'+args.variant+'-'+uuid4().hex)
    folder.mkdir()
    print(folder, flush=True)
    report = {'variant':args.variant, 'scope':'Technical catalogue and frozen selector comparison only'}
    with _service_instance():
        pythoncom.CoInitialize()
        try:
            audit(cad_session.bound_connector({'pid':args.pid})(), runtime.read(args.input_request)['design_inputs'],
                  folder, args.variant, report)
        except Exception as error:
            report['error'] = repr(error)
            raise
        finally:
            pythoncom.CoUninitialize()
            (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
