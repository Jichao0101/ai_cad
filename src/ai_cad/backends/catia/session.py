"""Only attach to an existing, unambiguous standard V5 host."""
from pathlib import Path


def verify_host(pid, exe, processes, app):
    if not pid or not exe.is_absolute() or exe.name.lower() != "cnext.exe":
        raise ValueError("Expected an absolute path to CNEXT.exe and an explicit PID")
    if processes != [(pid, exe)]:
        raise RuntimeError("CATIA process binding is missing or ambiguous")
    if app.Caption != "CATIA V5" or Path(app.FullName).resolve() != exe:
        raise RuntimeError("Only standard V5 at the bound executable is supported")


def connect(pid, exe):
    import win32com.client
    wmi = win32com.client.GetObject("winmgmts:")
    processes = [(int(p.ProcessId), Path(p.ExecutablePath or "").resolve())
                 for p in wmi.ExecQuery("SELECT ProcessId,ExecutablePath FROM Win32_Process WHERE Name='CNEXT.exe'")]
    app = win32com.client.GetActiveObject("CATIA.Application")
    verify_host(pid, exe, processes, app)
    return app
