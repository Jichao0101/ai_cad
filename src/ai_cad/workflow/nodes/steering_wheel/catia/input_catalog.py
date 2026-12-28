from ai_cad.operators.cad.construction import ops
import math

def surface_edges(document, object_path):
    """读取当前输入面的边候选；编号仅用于本次展示，跨任务绑定使用版本和几何。"""
    from .inputs import resolve_object
    from .rim_guides import _topology, _values

    feature = resolve_object(document.Part, object_path)
    spa = ops().metrology(document)
    measured = spa.GetMeasurable(ops().references(document.Part)(feature))
    if int(measured.GeometryName) not in (3, 4, 5, 6, 7):
        raise ValueError('边候选需要选择曲面对象')
    result = []
    for reference in _topology(document, feature, 'CGMEdge'):
        edge = spa.GetMeasurable(reference)
        length = float(edge.Length)
        if not math.isfinite(length) or length <= 0:
            raise ValueError('曲面包含无效边长度')
        result.append({'candidate_id': str(len(result)), 'length_mm': length,
                       'samples_mm': _values(edge, 'GetPointsOnCurve', 9)})
    if not result:
        raise ValueError('所选曲面未提供可读取的边')
    return result

def section_curves(app, definition):
    """在自有临时Part重用输入导入及关联对称面工序，返回截交选择候选后关闭。"""
    from contextlib import ExitStack
    from ai_cad.domain.steering_wheel import input_bindings, flow
    from . import design_inputs, native_symmetry, section_sources, checks

    frozen = definition['input_snapshot']
    input_bindings.verify(frozen)
    steps = definition['steps']
    if [s['operation'] for s in steps[:2]] != ['design_inputs','native_symmetry']:
        raise ValueError('Section preview requires the registered import/symmetry prefix')
    sections = [s for s in steps if s['operation']=='section_sources']
    if len(sections) != 1:
        raise ValueError('Section preview requires one registered intersection step')
    defaults = {key:value['default'] for key,value in definition['parameters'].items()}
    imported = flow.resolve(steps[0]['parameters'], defaults)
    symmetry = flow.resolve(steps[1]['parameters'], defaults)
    section = flow.resolve(sections[0]['parameters'], defaults)
    with ExitStack() as owned:
        originals, selected = {}, {}
        for name,binding in imported['bindings'].items():
            identity = steps[0]['inputs'][binding['source']]
            source = definition['external_objects'][identity]
            if binding['source'] not in originals:
                document = app.Documents.NewFrom(source['path'])
                owned.callback(document.Close)
                originals[binding['source']] = document
            selected[name] = {'source':binding['source'], 'object_path':source['objects'][binding['binding']]}
        document = app.Documents.Add('Part')
        owned.callback(document.Close)
        imported_measurements = design_inputs.create(originals,document,selected,imported['expected_families'])
        paths = symmetry['object_paths']
        symmetry_measurements = native_symmetry.create(document,
            [[paths[name] for name in pair] for pair in symmetry['point_pairs']],
            paths[symmetry['column_binding']],symmetry['positive_normal'])
        # 预览也检查登记的技术出口，不以显示候选代替基准有效性。
        for step, measurements in zip(steps[:2], [imported_measurements,symmetry_measurements]):
            if any(not result['passed'] for result in checks.evaluate(step,measurements)):
                raise ValueError('Section preview basis check failed: '+step['id'])
        edges = section_sources.intersect(document,section['surface_path'],section['plane_path'])
        candidates = [{'candidate_id':str(i), 'length_mm':e['length_mm'], 'samples_mm':e['samples_mm']}
                      for i,e in enumerate(edges)]
    input_bindings.verify(frozen)
    return {'input_snapshot':frozen, 'candidates':candidates, 'roles':list(section_sources.CURVE_NAMES),
            'scope':'Intersection with current registered associative symmetry; temporary geometry, no saved design task'}
