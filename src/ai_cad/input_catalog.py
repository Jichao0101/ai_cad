"""在串行CAD线程内读取输入构造树；只返回对象路径，不推断业务角色。"""
from collections import Counter
import math
from pathlib import Path

from .steering_wheel.runtime import digest


def objects(part):
    """枚举可定位的几何对象，重复名称无法唯一绑定，因此不列为候选。"""
    result, issues = [], []

    def visit(owner, prefix, collections):
        for name in collections:
            try:
                collection = getattr(owner, name)
            except AttributeError:
                continue
            if collection is None:
                continue
            children = [collection.Item(i) for i in range(1, collection.Count + 1)]
            names = [str(child.Name) for child in children]
            counts = Counter(names)
            for child, title in zip(children, names):
                path = prefix + [{'collection': name, 'name': title}]
                label = ' / '.join(segment['name'] for segment in path)
                if counts[title] != 1:
                    issues.append('同一集合内重名，无法唯一绑定：' + label)
                    continue
                if name in {'HybridBodies', 'Bodies'}:
                    visit(child, path, ('HybridBodies', 'HybridShapes', 'Shapes', 'Sketches', 'HybridSketches'))
                else:
                    result.append({'label': label, 'object_path': path})

    visit(part, [], ('HybridBodies', 'Bodies'))
    return result, list(dict.fromkeys(issues))


def surface_edges(document, object_path):
    """读取当前输入面的边候选；编号仅用于本次展示，跨任务绑定使用版本和几何。"""
    from .steering_wheel.inputs import resolve_object
    from .steering_wheel.rim_guides import _topology, _values

    feature = resolve_object(document.Part, object_path)
    spa = document.GetWorkbench('SPAWorkbench')
    measured = spa.GetMeasurable(document.Part.CreateReferenceFromObject(feature))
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


def _column_direction(document, feature):
    from .steering_wheel.native_symmetry import column_direction
    reference = document.Part.CreateReferenceFromObject(feature)
    measurable = document.GetWorkbench('SPAWorkbench').GetMeasurable(reference)
    try:
        return column_direction(measurable)
    except Exception as error:
        raise ValueError('无法读取管柱直线方向，请核对管柱轴线。') from error


def check_symmetry_preview(spec, positions, direction):
    """使用登记流程的配对和正向，在列出引导边前检查跨文件基准。"""
    from .steering_wheel import native_symmetry, symmetry_points
    pairs = [[positions[name] for name in pair] for pair in spec['point_pairs']]
    try:
        geometry = symmetry_points.solve(pairs, spec['positive_normal'])
    except ValueError as error:
        raise ValueError('请核对四个特征点的配对和设计坐标方向。' + str(error)) from error
    try:
        native_symmetry.check_column_geometry(positions[spec['column_binding']], direction, geometry)
    except ValueError as error:
        raise ValueError('管柱轴线与对称基准不一致，请核对文件坐标和管柱选择。' + str(error)) from error


def inspect(app, files, surface=None, preview=None):
    """复用已保存的同路径文档，仅关闭本次打开的文档，不修改或保存源件。"""
    if surface is not None and surface['source'] not in {'source_' + str(i) for i in range(len(files))}:
        raise ValueError('曲面来源不在输入文件中')
    sources, candidates, issues = {}, [], []
    symmetry = preview.get('symmetry') if preview else None
    positions, direction = {}, None
    order = list(enumerate(files))
    if preview:
        # 先核对其他文件，最后才在 A 面文件中枚举大量边，保留原始 source 编号。
        order.sort(key=lambda pair: f'source_{pair[0]}' == surface['source'])
    for index, filename in order:
        path = Path(filename)
        identity = 'source_' + str(index)
        before = digest(path)
        if preview and before != preview['sources'][identity]['sha256']:
            raise ValueError('设计输入版本已变化，请重新选择对象：' + path.name)
        selected = surface is not None and surface['source'] == identity
        if selected and before != surface['sha256']:
            raise ValueError('输入版本已变化，请重新选择曲面')
        matches = []
        for i in range(1, app.Documents.Count + 1):
            document = app.Documents.Item(i)
            if str(Path(document.FullName).resolve()).casefold() == str(path).casefold():
                matches.append(document)
        if len(matches) > 1:
            raise ValueError('输入文档在会话中不唯一：' + path.name)
        owned = not matches
        document = matches[0] if matches else app.Documents.Open(str(path))
        if preview and str(Path(document.FullName).resolve()).casefold() != str(path).casefold():
            raise ValueError('CATIA 返回的文档与选定输入不一致，已停止读取：' + path.name)
        try:
            if not document.Saved:
                raise ValueError('请先保存输入文档：' + path.name)
            entries, warnings = objects(document.Part)
            if preview:
                from .steering_wheel import design_inputs
                for role, binding in preview['bindings'].items():
                    if binding['source'] != identity:
                        continue
                    if binding['object_path'] not in [entry['object_path'] for entry in entries]:
                        raise ValueError(f'{path.name} 中无法唯一定位“{role}”，请重新选择对象。')
                    feature = design_inputs.resolve_object(document.Part, binding['object_path'])
                    measured = design_inputs.measure_role(document, feature, role, preview['required_roles'][role])
                    if symmetry and role == symmetry['column_binding']:
                        direction = _column_direction(document, feature)
                    if symmetry and measured['family'] in ('point', 'curve'):
                        positions[role] = measured['positions_mm']
                if selected and symmetry:
                    check_symmetry_preview(symmetry, positions, direction)
            if selected:
                if surface['object_path'] not in [entry['object_path'] for entry in entries]:
                    raise ValueError('曲面对象路径不在当前输入候选中')
                edges = surface_edges(document, surface['object_path'])
            candidates.extend({**entry, 'source': identity, 'file': path.name} for entry in entries)
            issues.extend(path.name + '：' + warning for warning in warnings)
            if not document.Saved or digest(path) != before:
                raise ValueError('读取期间输入发生变化：' + path.name)
            sources[identity] = {'path': str(path), 'sha256': before}
        finally:
            if owned:
                document.Close()
    result = {'sources': sources, 'objects': candidates, 'issues': issues}
    if surface is not None:
        result['surface_edges'] = {'source': surface['source'], 'sha256': surface['sha256'],
                                   'object_path': surface['object_path'], 'candidates': edges,
                                   'scope': 'current input edges; no outer-contour or guide-role inference'}
    return result


def section_curves(app, definition):
    """在自有临时Part重用输入导入及关联对称面工序，返回截交选择候选后关闭。"""
    from contextlib import ExitStack
    from . import input_bindings
    from .steering_wheel import design_inputs, native_symmetry, section_sources, flow, checks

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
