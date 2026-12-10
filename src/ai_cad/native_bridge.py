"""串行CAD执行端的宿主内CAA调用；只传递固定参数，不编排流程或保存文档。"""
import math
import time
from pathlib import Path
from threading import Lock

from ai_cad import cad_session

_command_lock = Lock()
_configure = '''Function ConfigureNative(document, report, sketch, source, axis, offset)
Dim shell, env
Set shell = CreateObject("WScript.Shell")
Set env = shell.Environment("PROCESS")
env("AI_CAD_NATIVE_DOCUMENT") = document
env("AI_CAD_NATIVE_REPORT") = report
env("AI_CAD_OFFSET_SKETCH") = sketch
env("AI_CAD_OFFSET_SOURCE") = source
env("AI_CAD_OFFSET_AXIS") = axis
env("AI_CAD_OFFSET_MM") = offset
ConfigureNative = Array(env("AI_CAD_NATIVE_DOCUMENT"), env("AI_CAD_NATIVE_REPORT"), _
 env("AI_CAD_OFFSET_SKETCH"), env("AI_CAD_OFFSET_SOURCE"), _
 env("AI_CAD_OFFSET_AXIS"), env("AI_CAD_OFFSET_MM"))
End Function'''

_configure_position = '''Function ConfigureNative(document, report, sketch, axis, plane)
Dim shell, env
Set shell = CreateObject("WScript.Shell")
Set env = shell.Environment("PROCESS")
env("AI_CAD_NATIVE_DOCUMENT") = document
env("AI_CAD_NATIVE_REPORT") = report
env("AI_CAD_POSITION_SKETCH") = sketch
env("AI_CAD_POSITION_AXIS") = axis
env("AI_CAD_POSITION_PLANE") = plane
ConfigureNative = Array(env("AI_CAD_NATIVE_DOCUMENT"), env("AI_CAD_NATIVE_REPORT"), _
 env("AI_CAD_POSITION_SKETCH"), env("AI_CAD_POSITION_AXIS"), env("AI_CAD_POSITION_PLANE"))
End Function'''


def position_sketch(document, run_dir, *, sketch, axis, plane):
    """绑定空草图的关联支撑和坐标方向；不创建偏置，失败不重放。"""
    if (plane not in {'XY', 'YZ'} or not all(isinstance(v,str) and v and '\0' not in v for v in (sketch,axis))):
        raise ValueError('Explicit sketch, axis and XY/YZ plane required')
    rows = _invoke(document, run_dir, 'AI CAD position sketch', (sketch,axis,plane), configure=_configure_position)
    positions = [row for row in rows if row.get('record')=='sketch_position']
    if len(positions)!=1 or positions[0].get('plane')!=plane:
        raise ValueError('Native positioning did not report the requested plane')
    return rows


def set_surface_offset(document, run_dir, *, target, field, deviation_native=0.0):
    """单项设置曲面偏置并读回；原生偏差不隐式转换单位，不更新或保存。"""
    if not isinstance(target, str) or not target or '\0' in target:
        raise ValueError('Explicit surface offset target required')
    if field not in {'constant', 'deviation_native'}:
        raise ValueError('Unsupported surface offset field')
    if (type(deviation_native) not in (int, float) or not math.isfinite(deviation_native)
            or deviation_native < 0 or (field == 'constant' and deviation_native != 0)):
        raise ValueError('Invalid native deviation')
    configure = '''Function ConfigureNative(document, report, target, field, value)
Dim env
Set env = CreateObject("WScript.Shell").Environment("PROCESS")
env("AI_CAD_NATIVE_DOCUMENT") = document
env("AI_CAD_NATIVE_REPORT") = report
env("AI_CAD_SURFACE_TARGET") = target
env("AI_CAD_SURFACE_FIELD") = field
env("AI_CAD_SURFACE_VALUE") = value
ConfigureNative = Array(env("AI_CAD_NATIVE_DOCUMENT"), env("AI_CAD_NATIVE_REPORT"), _
 env("AI_CAD_SURFACE_TARGET"), env("AI_CAD_SURFACE_FIELD"), env("AI_CAD_SURFACE_VALUE"))
End Function'''
    rows = _invoke(document, run_dir, 'AI CAD set surface offset',
                   (target, field, str(float(deviation_native))), configure=configure)
    matches = [r for r in rows if r.get('record') == 'surface_offset'
               and r.get('feature', {}).get('alias') == target]
    key, expected = ('offset_type', 0) if field == 'constant' else ('deviation_native', deviation_native)
    if len(matches) != 1 or matches[0].get(key) != expected:
        raise ValueError('Native surface offset setting did not read back consistently')
    return rows


def read_offsets(document, run_dir):
    """只读当前绑定宿主中的指定文档，返回含引用和有符号值的原生报告。"""
    return _invoke(document, run_dir, "AI CAD read sketch offsets", ("", "", "", ""))


def create_section_offset(document, run_dir, *, sketch, source, axis, offset_mm):
    """在空草图内创建关联轴系的求交偏置；失败不重试，产物由调用方核对。"""
    arguments = _offset_arguments(sketch, source, axis, offset_mm)
    rows = _invoke(document, run_dir, "AI CAD create section offset", arguments)
    offsets = [row for row in rows if row.get("record") == "offset"
               and row.get("sketch", {}).get("alias") == sketch]
    if len(offsets) != 1:
        raise ValueError("Native creation did not report exactly one target sketch offset")
    offset = offsets[0]
    value = offset.get("internal_value")
    if (offset.get("reference", {}).get("alias") != source
            or offset.get("geometry", {}).get("type") != "OffsetGeometrySet"
            or offset.get("external_operation_mode") != 1
            or offset.get("propagation_type") != 0
            or offset.get("corner_type") != 1
            or type(value) not in (int, float) or not math.isfinite(value)
            or abs(value - offset_mm / 1000.0) > 1e-12):
        raise ValueError("Native created offset does not match requested reference, mode or value")
    return rows


def create_internal_section_offset(document, run_dir, *, sketch, source, axis, offset_mm):
    """向ZX定位草图添加关联投影及内部偏置；已存在同源投影时原生命令拒绝重放。"""
    arguments = _offset_arguments(sketch, source, axis, offset_mm)
    rows = _invoke(document, run_dir, "AI CAD create internal section offset", arguments)
    offsets = [row for row in rows if row.get("record") == "offset"
               and row.get("sketch", {}).get("alias") == sketch
               and row.get("reference", {}).get("alias") == source + "_Projection"]
    if len(offsets) != 1:
        raise ValueError("Native internal offset did not report one matching projected reference")
    offset = offsets[0]
    value = offset.get("internal_value")
    if (offset.get("geometry", {}).get("type") != "2DOffsetCurve"
            or "external_operation_mode" in offset or offset.get("corner_type") != 1
            or type(value) not in (int, float) or not math.isfinite(value)
            or abs(value - offset_mm / 1000.0) > 1e-12):
        raise ValueError("Native internal offset does not match requested type or value")
    return rows


def _offset_arguments(sketch, source, axis, offset_mm):
    if not all(isinstance(value, str) and value and "\0" not in value
               for value in (sketch, source, axis)):
        raise ValueError("Explicit nonempty sketch, source and axis aliases required")
    if type(offset_mm) not in (int, float) or not math.isfinite(offset_mm) or offset_mm == 0:
        raise ValueError("Finite nonzero offset in millimetres required")
    return (sketch, source, axis, str(float(offset_mm)))


def _require_client_addin(pid):
    """命令头由客户端DLL登记；普通V5窗口缺少它时不触发未知命令弹窗。"""
    import win32api, win32process
    handle = win32api.OpenProcess(0x0400 | 0x0010, False, pid)
    try:
        modules = win32process.EnumProcessModules(handle)
        loaded = any(Path(win32process.GetModuleFileNameEx(handle, module)).name.casefold()
                     == 'aicadclient.dll' for module in modules)
    finally:
        handle.Close()
    if not loaded:
        raise RuntimeError('AI CAD client add-in is not loaded in this CATIA process; '
                           'launch standard V5 with the configured AI CAD CATEnv before running native commands')


def _invoke(document, run_dir, command, arguments, *, configure=_configure):
    # 与服务单worker一致；拒绝同进程并发覆盖宿主命令参数。
    if not _command_lock.acquire(blocking=False):
        raise RuntimeError("Native CAD command is busy")
    command_started = False
    try:
        app = cad_session.connect()
        pids = cad_session.application_processes(app.FullName)
        if len(pids) != 1:
            raise ValueError("Native command requires one standard V5 host")
        _require_client_addin(pids[0])
        path = Path(document.FullName).resolve(strict=True)
        document.Activate()
        if Path(app.ActiveDocument.FullName).resolve() != path:
            raise ValueError("Native target document is not active")
        run = Path(run_dir).resolve()
        run.mkdir(parents=True, exist_ok=False)
        report = run / "offsets.jsonl"
        values = (str(path), str(report), *arguments)
        # 参数作为VARIANT传递，不插入脚本文本；中文不经过CATEnv的ANSI解析。
        actual = app.SystemService.Evaluate(configure, 0, "ConfigureNative", values)
        # SystemService.Environ可能保留启动值；读取实际写入的Windows进程环境。
        if not isinstance(actual, (tuple, list)) or tuple(actual) != values:
            raise RuntimeError("Native command arguments did not round-trip")
        command_started = True
        app.StartCommand(command)  # 只调用一次；超时/异常都不能解释为未发生修改。
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if report.exists():
                try:
                    with report.open("rb") as stream:
                        payload = stream.read()
                except PermissionError:
                    time.sleep(0.1)
                    continue  # CAA独占句柄尚未关闭，继续观察同一次调用。
                if payload:
                    from ai_cad.native_report import read_report
                    return read_report(report, 0, expected_host_pid=pids[0])
            time.sleep(0.1)
        raise TimeoutError(f"Native command result unknown; inspect {report}; do not replay")
    except BaseException as error:
        if command_started:
            error.cad_native_command = {'command':command, 'status':'unresolved'}
        raise
    finally:
        _command_lock.release()
