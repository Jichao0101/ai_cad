"""在串行CAD线程内读取输入构造树；只返回对象路径，不推断业务角色。"""
from collections import Counter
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


def inspect(app, files):
    """复用已保存的同路径文档，仅关闭本次打开的文档，不修改或保存源件。"""
    sources, candidates, issues = {}, [], []
    for index, filename in enumerate(files):
        path = Path(filename)
        identity = 'source_' + str(index)
        before = digest(path)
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
            candidates.extend({**entry, 'source': identity, 'file': path.name} for entry in entries)
            issues.extend(path.name + '：' + warning for warning in warnings)
            if not document.Saved or digest(path) != before:
                raise ValueError('读取期间输入发生变化：' + path.name)
            sources[identity] = {'path': str(path), 'sha256': before}
        finally:
            if owned:
                document.Close()
    return {'sources': sources, 'objects': candidates, 'issues': issues}
