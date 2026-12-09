"""CATIA会话绑定：仅在CAD工作线程内获取和使用COM对象。"""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

_connector = ContextVar("cad_connector", default=None)


def _require_standard_v5(app):
    """用户限定标准V5；连接前筛除学生/演示会话，不将标题当作许可授权证明。"""
    try:
        caption = str(app.Caption).strip()
    except Exception as error:
        raise ValueError("Cannot verify standard CATIA V5 session identity") from error
    if caption != "CATIA V5":
        raise ValueError("Expected standard CATIA V5 session; actual caption: " + caption)
    return app


def connect():
    """服务设置绑定连接器；旧CLI临时保留原连接方式，直到迁移完毕。"""
    connector = _connector.get()
    if connector is not None:
        return _require_standard_v5(connector())
    import win32com.client
    return _require_standard_v5(win32com.client.GetActiveObject("CATIA.Application"))


def bound_connector(binding):
    """新建设计绑定宿主；显式文档绑定另用于已有文档操作，不猜测活动文档。"""
    if set(binding) not in ({"pid"}, {"pid", "document"}) or type(binding["pid"]) is not int or binding["pid"] <= 0:
        raise ValueError("Binding requires a positive pid and optional saved document")
    document = None
    if "document" in binding:
        if not isinstance(binding["document"], str) or not Path(binding["document"]).is_absolute():
            raise ValueError("Binding requires an absolute saved document path")
        document = str(Path(binding["document"]).resolve())
    def acquire():
        import win32com.client
        app = _require_standard_v5(win32com.client.GetActiveObject("CATIA.Application"))
        candidates = application_processes(app.FullName)
        if candidates != [binding["pid"]]:
            raise ValueError("CATIA process does not match client binding")
        if document is None:
            return app
        matches = []
        for index in range(1, app.Documents.Count + 1):
            doc = app.Documents.Item(index)
            try:
                if str(Path(doc.FullName).resolve()).casefold() == document.casefold():
                    matches.append(doc)
            except Exception:
                continue
        if len(matches) != 1:
            raise ValueError("Bound document is missing or ambiguous")
        return app
    return acquire


@contextmanager
def session(connector):
    """仅绑定当前worker上下文；异常退出也清除，避免后续任务借用旧会话。"""
    token = _connector.set(connector)
    try:
        yield
    finally:
        _connector.reset(token)


def application_processes(executable):
    """本版只接受唯一匹配的CATIA进程；不猜测ROT连接属于哪个实例。"""
    import win32api
    import win32process
    expected = str(Path(executable).resolve()).casefold()
    matches = []
    for pid in win32process.EnumProcesses():
        handle = None
        try:
            handle = win32api.OpenProcess(0x0400 | 0x0010, False, pid)
            path = win32process.GetModuleFileNameEx(handle, 0)
            if str(Path(path).resolve()).casefold() == expected:
                matches.append(pid)
        except Exception:
            continue
        finally:
            if handle is not None:
                handle.Close()
    return sorted(matches)
