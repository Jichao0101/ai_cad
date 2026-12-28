"""Local rendezvous keyed by host process lifetime, not just a recycled PID."""
from pathlib import Path
import os


def identity(pid):
    import win32api, win32process
    if type(pid) is not int or pid <= 0:
        raise ValueError("无效的宿主进程。")
    handle = win32api.OpenProcess(0x1000, False, pid)
    try:
        times = win32process.GetProcessTimes(handle)
        if win32process.GetExitCodeProcess(handle) != 259 or times["ExitTime"].year != 1601:
            raise ConnectionError("标准 V5 已退出，请从新宿主打开面板。")
        created = times["CreationTime"]
    finally:
        handle.Close()
    return f"{pid}-{int(created.timestamp()*1000)}"


def directory(key):
    return Path(os.environ["LOCALAPPDATA"]) / "AI-CAD2" / "sessions" / key
