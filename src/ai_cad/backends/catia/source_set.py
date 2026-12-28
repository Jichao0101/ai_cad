"""Versioned CATPart intake. Only metadata and measured coordinates leave COM."""
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
import stat
from uuid import uuid4

from .geometry import _vector, _numbers
from .inventory import objects, open_readonly
from .reader import digest
from .workspace import clone


def enumerate_paths(owner, prefix=()):
    for collection in ("HybridBodies", "Bodies", "HybridShapes", "Shapes", "Sketches", "HybridSketches"):
        items = getattr(owner, collection, None)
        if items is None:
            continue
        children = objects(items)
        names = [child.Name for child in children]
        counts = Counter(names)
        for child, name in zip(children, names):
            if not name or counts[name] != 1:
                continue
            path = (*prefix, dict(collection=collection, name=name))
            if collection in ("HybridBodies", "Bodies"):
                yield from enumerate_paths(child, path)
            else:
                yield list(path)


def locate(part, path):
    for segment in path:
        matches = [obj for obj in objects(getattr(part, segment["collection"]))
                   if obj.Name == segment["name"]]
        if len(matches) != 1:
            raise ValueError("对象路径已失效或存在同名对象。")
        part = matches[0]
    return part


def measure_feature(doc, obj):
    ref = doc.Part.CreateReferenceFromObject(obj)
    m = doc.GetWorkbench("SPAWorkbench").GetMeasurable(ref)
    kind = int(m.GeometryName)
    if kind == 11:
        return dict(family="point", positions_mm=_vector(m, "GetPoint", 3))
    if kind in (8, 9, 10):
        family, method, count, size = "curve", "GetPointsOnCurve", 9, m.Length
    elif kind in (3, 4, 5, 6, 7):
        family, method, count, size = "surface", "GetCOG", 3, m.Area * 1e6
    else:
        raise ValueError("请选择点、曲线或曲面。")
    if _numbers([size])[0] <= 0:
        raise ValueError("空几何对象。")
    return dict(family=family, positions_mm=_vector(m, method, count),
                size=size, unit="mm" if family=="curve" else "mm²")


def check_files(files):
    if not isinstance(files, list) or not files:
        raise ValueError("请添加设计文件。")
    paths = []
    for value in files:
        if not isinstance(value, str) or not Path(value).is_absolute():
            raise ValueError("需要 CATPart 完整路径。")
        path = Path(value).resolve(strict=True)
        if not path.is_file() or path.suffix.lower() != ".catpart" or path in paths:
            raise ValueError("请选择不重复的 CATPart 文件。")
        paths.append(path)
    return paths


class Sources:
    def __init__(self, host, root, files):
        self.host = host
        self.files = {}
        self.copies = {}
        for index, path in enumerate(check_files(files)):
            key = str(index)
            version = digest(path)
            copy = root / (uuid4().hex + ".CATPart")
            clone(path, copy, version)
            copy.chmod(stat.S_IREAD)
            self.files[key] = dict(path=str(path), sha256=version)
            self.copies[key] = copy

    def verify(self):
        for key, info in self.files.items():
            if any(digest(p)!=info["sha256"] for p in (Path(info["path"]),self.copies[key])):
                raise ValueError("输入文件已变化，请重新选择。")

    @contextmanager
    def document(self, key):
        self.verify()
        app = self.host.app()
        if any(d.Path and Path(d.FullName).resolve()==Path(self.files[key]["path"])
               for d in objects(app.Documents)):
            raise ValueError("请先关闭已保存的输入原件，再检查副本。")
        with open_readonly(app, self.copies[key]) as doc:
            yield doc
        self.verify()

    def inventory(self):
        rows = []
        for key, info in self.files.items():
            with self.document(key) as doc:
                mm = doc.Part.Parameters.Units.Item("mm")
                if abs(mm.ConvertToMKS(1.)-.001)>1e-12 or abs(mm.ConvertToStorageUnit(1.)-1)>1e-12:
                    raise ValueError("文件长度单位无法按毫米读取。")
                for path in enumerate_paths(doc.Part):
                    rows.append(dict(source=key, path=path, label=Path(info["path"]).name+
                                     " / "+" / ".join(p["name"] for p in path)))
        return rows

    def measure(self, bindings):
        result = {}
        for key in self.files:
            with self.document(key) as doc:
                for role, obj in bindings.items():
                    if obj["source"]==key:
                        result[role] = measure_feature(doc, locate(doc.Part, obj["path"]))
        return result
