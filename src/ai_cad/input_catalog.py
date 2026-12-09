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


def inspect(app, files, surface=None):
    """复用已保存的同路径文档，仅关闭本次打开的文档，不修改或保存源件。"""
    if surface is not None and surface['source'] not in {'source_' + str(i) for i in range(len(files))}:
        raise ValueError('曲面来源不在输入文件中')
    sources, candidates, issues = {}, [], []
    for index, filename in enumerate(files):
        path = Path(filename)
        identity = 'source_' + str(index)
        before = digest(path)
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
        try:
            if not document.Saved:
                raise ValueError('请先保存输入文档：' + path.name)
            entries, warnings = objects(document.Part)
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
