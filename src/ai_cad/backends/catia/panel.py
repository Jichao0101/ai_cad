"""Host observations and owned previews. Call only on the dedicated CAD thread."""
from pathlib import Path
from uuid import uuid4
import stat
from .reader import digest
from .session import connect
from .workspace import clone
from .inventory import inspect_copy,objects
from .geometry import distance,signature


from contextlib import contextmanager


@contextmanager
def cad_thread():
    import pythoncom
    pythoncom.CoInitialize()
    try:
        yield
    finally:
        pythoncom.CoUninitialize()


class Host:
    def __init__(self,pid,exe):
        self.pid,self.exe=pid,exe
        self.preview_path=None

    def app(self):
        return connect(self.pid,self.exe)

    def selected(self):
        app=self.app()
        if not app.Documents.Count:
            raise ValueError("请先在已保存的 CATPart 中选择一张或两张曲面。")
        doc=app.ActiveDocument
        if not doc.Saved or not doc.Path or not doc.Name.lower().endswith(".catpart"):
            raise ValueError("请保存并激活目标 CATPart。")
        selection=doc.Selection
        if selection.Count2 not in (1,2):
            raise ValueError("请在 V5 中选择一张或两张不同曲面。")
        keys=[selection.Item2(i+1).Reference.DisplayName for i in range(selection.Count2)]
        if not all(keys) or len(set(keys))!=len(keys):
            raise ValueError("选择对象无法唯一识别。")
        return dict(path=doc.FullName,version=digest(Path(doc.FullName)),keys=keys)

    def measure(self,identity):
        if self.selected()!=identity:
            raise ValueError("当前文档或选择已变化，请重新引用。")
        doc=self.app().ActiveDocument
        refs=[doc.Selection.Item2(i+1).Value for i in range(len(identity['keys']))]
        result=signature(doc,refs[0]) if len(refs)==1 else distance(doc,*refs)
        if self.selected()!=identity:
            raise ValueError("测量期间选择发生变化。")
        return result

    def inspect(self,path,version,root):
        app=self.app()
        if any(d.Path and Path(d.FullName).resolve()==path for d in objects(app.Documents)):
            raise ValueError("文件已在 V5 打开。请引用选中几何，或关闭已保存的原件后读取副本。")
        copy=root/(uuid4().hex+".CATPart")
        clone(path,copy,version)
        copy.chmod(stat.S_IREAD)
        obs=inspect_copy(app,copy)
        if digest(path)!=version or digest(copy)!=version:
            raise ValueError("读取期间文件发生变化。")
        return dict(groups=[g["name"] for g in obs["groups"]],bodies=len(obs["bodies"]),axes=len(obs["axes"]))

    def close_preview(self):
        if not self.preview_path:
            return
        for doc in objects(self.app().Documents):
            if doc.Path and Path(doc.FullName).resolve()==self.preview_path:
                if not doc.ReadOnly or not doc.Saved:
                    raise ValueError("预览已发生变化，请先核对 V5 窗口。")
                doc.Close()
                break
        self.preview_path=None

    def preview(self,path):
        self.close_preview()
        app=self.app()
        if app.Documents.Count:
            raise ValueError("为避免同标识冲突，请先关闭其他文档再预览候选。")
        doc=app.Documents.Open(str(path))
        if not doc.ReadOnly or Path(doc.FullName).resolve()!=path:
            raise ValueError("预览身份不符，已停止。")
        self.preview_path=path
        app.ActiveWindow.ActiveViewer.Reframe()
