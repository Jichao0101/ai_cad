"""用户级部署与日常服务发现；不执行CAD工序，不持有任务状态。"""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

if __package__:
    from .cli import call
else:
    from cli import call


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


@contextmanager
def maintenance_lock(data):
    """安装、卸载和插件发现共用进程锁，防止同时部署或重复启动。"""
    import msvcrt
    data = Path(data); data.mkdir(parents=True, exist_ok=True)
    with (data/'maintenance.lock').open('a+b') as stream:
        stream.seek(0); stream.write(b'0'); stream.flush(); stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise ValueError('安装或启动正在进行，请稍后重试') from None
        try:
            yield
        finally:
            stream.seek(0); msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def _owned(root, relative):
    path = root/relative
    if Path(relative).is_absolute() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('安装清单路径越界：'+relative)
    return path


def _key_scope(settings):
    # 与模型请求拼接路径的处理一致。端口、路径或主机改变均需重新录入。
    return hashlib.sha256(settings['endpoint'].rstrip('/').encode('utf-8')).digest()


def model_key(data, settings):
    if settings['mode'] == 'local':
        return ''
    import win32crypt, pywintypes
    try:
        blob = (data/'model-key.dpapi').read_bytes()
        return win32crypt.CryptUnprotectData(blob, _key_scope(settings), None, None, 0)[1].decode('utf-8')
    except (FileNotFoundError, pywintypes.error, UnicodeError):
        raise ValueError('当前公网地址没有可用的已绑定密钥，请重新填写 API Key。') from None


def _store_key(data, settings, key):
    if settings['mode'] == 'local' or not key.strip():
        return
    import win32crypt
    blob = win32crypt.CryptProtectData(key.strip().encode('utf-8'), 'AI CAD model key',
                                      _key_scope(settings), None, None, 0)
    temporary = data/'model-key.dpapi.tmp'
    temporary.write_bytes(blob)
    temporary.replace(data/'model-key.dpapi')


def _require_idle(data):
    """维护只允许服务已退出；不将卸载变成强制中止CAD任务。"""
    import win32process
    if (data/'service-process.json').exists():
        pid = read(data/'service-process.json')['pid']
        if pid in win32process.EnumProcesses():
            raise ValueError('服务仍运行，请先正常停止服务再维护')
    # WMI只查询进程，不创建CATIA自动化实例。
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    service = None
    try:
        service = win32com.client.GetObject('winmgmts:')
        if list(service.ExecQuery("SELECT ProcessId FROM Win32_Process WHERE Name='CNEXT.exe'")):
            raise ValueError('请先关闭CATIA，再安装或卸载插件')
        registration = data/'installation.json'
        if registration.is_file():
            executable = Path(read(registration)['root']).resolve()/'ai-cad.exe'
            for process in service.ExecQuery("SELECT ExecutablePath FROM Win32_Process WHERE Name='ai-cad.exe'"):
                if process.ExecutablePath and Path(process.ExecutablePath).resolve() == executable:
                    raise ValueError('本安装的程序仍在运行，请关闭设计面板和启动提示后重试')
    finally:
        service = None
        pythoncom.CoUninitialize()


def _shortcut(data, catia, host):
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    shortcut = None
    try:
        shortcut = win32com.client.Dispatch('WScript.Shell').CreateShortcut(str(data/'CATIA - AI CAD.lnk'))
        shortcut.TargetPath = str(catia/'code/bin/CATSTART.exe')
        shortcut.Arguments = subprocess.list2cmdline(['-run', 'CNEXT', '-env', 'AICAD', '-direnv', str(host), '-nowindow'])
        shortcut.WorkingDirectory = str(catia/'code/bin')
        shortcut.Save()
    finally:
        shortcut = None
        pythoncom.CoUninitialize()


def install(source, destination, data, settings, key):
    """仅复制发行清单文件。安装登记最后发布，失败不宣称插件已安装。"""
    source = Path(source).resolve(strict=True)
    destination = Path(destination).resolve()
    data = Path(data).resolve()
    if (source/'native/win_b64').is_dir():
        if __package__:
            from .setup import plugin_environment
        else:
            from setup import plugin_environment
        settings = plugin_environment(settings)
    if destination == source or destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError('安装目录与发行包目录必须独立')
    if data.is_relative_to(destination) or destination.is_relative_to(data):
        raise ValueError('程序目录和用户数据目录必须分开')
    with maintenance_lock(data):
        _require_idle(data)
        if (data/'installation.json').exists() or destination.exists():
            raise ValueError('已有安装或目录，请先卸载，或选择新的空目录')
        if not key.strip():
            model_key(data, settings)
        manifest = read(source/'package-manifest.json')
        records = dict(manifest['files'])
        if 'ai-cad.exe' not in records:
            raise ValueError('需要完整冻结发行包，源码目录不能安装')
        for relative, digest in records.items():
            path = _owned(source, relative)
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError('发行文件校验失败：'+relative)
        records['package-manifest.json'] = hashlib.sha256((source/'package-manifest.json').read_bytes()).hexdigest()
        destination.mkdir(parents=True)
        # 仅清理本次新建目录内已登记文件，不递归删除任何未知内容。
        copied = []
        try:
            for relative in records:
                target = _owned(destination, relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source/relative, target); copied.append(relative)
            if __package__:
                from .setup import prepare
            else:
                from setup import prepare
            validation = data/'sessions'/uuid.uuid4().hex
            prepared = prepare(destination, validation, settings, '')
            host = data/'hosts'/uuid.uuid4().hex
            if prepared['native']:
                result = subprocess.run([str(destination/'ai-cad.exe'), 'configure',
                    '--client', str(destination/'ai-cad.exe'), '--installation', str(data/'installation.json'),
                    '--catia', str(prepared['catia']), '--runtime', str(prepared['runtime']),
                    '--base-env', settings['base_env'], '--settings-source', settings['settings_source'],
                    '--output', str(host)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                (validation/'configure.log').write_bytes(result.stdout+result.stderr)
                if result.returncode:
                    raise ValueError('插件环境配置失败，查看 '+str(validation/'configure.log'))
                _shortcut(data, prepared['catia'], host)
            _store_key(data, settings, key)
            registration = {'schema_version': 1, 'root': str(destination), 'files': records,
                'settings': settings, 'host': str(host), 'plugin_configured': prepared['native'],
                'package_hash': records['package-manifest.json']}
            write(data/'installation.json', registration)
            return registration
        except Exception:
            (data/'CATIA - AI CAD.lnk').unlink(missing_ok=True)
            for relative in copied:
                _owned(destination, relative).unlink(missing_ok=True)
            for directory in sorted(destination.rglob('*'), key=lambda p: len(p.parts), reverse=True):
                if directory.is_dir() and not any(directory.iterdir()): directory.rmdir()
            if not any(destination.iterdir()): destination.rmdir()
            raise


def uninstall(data, clear_settings=False):
    """按安装清单删除未改动程序；保留业务产物、日志和未知/改动文件。"""
    data = Path(data).resolve()
    with maintenance_lock(data):
        _require_idle(data)
        record = read(data/'installation.json'); root = Path(record['root']).resolve()
        if Path(sys.executable).resolve().is_relative_to(root):
            raise ValueError('请从原发行包启动维护窗口卸载，不能删除正在运行的程序')
        # 删除前一次性验证全部路径，避免恶意/损坏清单造成部分越界操作。
        paths = [(name, _owned(root, name), digest) for name, digest in record['files'].items()]
        host = Path(record['host']).resolve()
        if not host.is_relative_to(data/'hosts'):
            raise ValueError('插件环境路径不属于本安装')
        preserved = []
        for name, path, digest in paths:
            if path.exists():
                if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    preserved.append(name)
                else:
                    path.unlink()
        directories = {parent for _, path, _ in paths for parent in path.parents if parent.is_relative_to(root)}
        for directory in sorted(directories, key=lambda p: len(p.parts), reverse=True):
            if directory.exists() and not any(directory.iterdir()): directory.rmdir()
        # 只移除启动入口；设置副本和诊断记录保留，不涉及原CATIA环境。
        for name in ('launch.cmd', 'AICAD.txt'): (host/name).unlink(missing_ok=True)
        (data/'CATIA - AI CAD.lnk').unlink(missing_ok=True)
        (data/'installation.json').unlink()
        if clear_settings:
            (data/'model-key.dpapi').unlink(missing_ok=True)
            (data/'retained-settings.json').unlink(missing_ok=True)
        else:
            write(data/'retained-settings.json', record['settings'])
        return preserved


def configure_model(data, settings, key):
    """模型配置可独立维护；宿主路径变化需要重新安装插件环境。"""
    data = Path(data).resolve()
    if not (data/'installation.json').is_file():
        raise ValueError('产品尚未安装：请先点击安装产品，安装时会一并保存模型配置')
    with maintenance_lock(data):
        process = data/'service-process.json'
        import win32process
        if process.exists() and read(process)['pid'] in win32process.EnumProcesses():
            raise ValueError('请先正常停止服务再修改模型配置')
        record = read(data/'installation.json')
        for name in ('catia', 'base_env', 'settings_source'):
            if settings[name] != record['settings'][name]:
                raise ValueError('修改CATIA环境需要卸载后重新安装')
        if __package__:
            from .setup import prepare
        else:
            from setup import prepare
        prepare(Path(record['root']), data/'sessions'/uuid.uuid4().hex, settings, '', installing=False)
        if not key.strip():
            model_key(data, settings)
        _store_key(data, settings, key)
        record['settings'] = settings
        write(data/'installation.json', record)
        return '模型配置已保存；下一次点击插件时生效。'


def stop(data):
    data = Path(data).resolve()
    with maintenance_lock(data):
        process_file = data/'service-process.json'
        import win32process
        if not process_file.exists() or read(process_file)['pid'] not in win32process.EnumProcesses():
            return '服务未运行。'
        process = read(process_file)
        call(read(process['connection']), 'POST', '/shutdown', {})
        deadline = time.monotonic()+15
        while process['pid'] in win32process.EnumProcesses():
            if time.monotonic() >= deadline: raise ValueError('服务尚未退出，未强制终止')
            time.sleep(.1)
        return '服务已正常退出。'


def ensure_service(registration):
    """同一安装复用服务；进程仍活但未响应时拒绝另开一个服务。"""
    registration = Path(registration).resolve(strict=True); data = registration.parent
    with maintenance_lock(data):
        record = read(registration); root = Path(record['root'])
        import win32process
        process_file = data/'service-process.json'
        if process_file.exists():
            running = read(process_file)
            if running['pid'] in win32process.EnumProcesses():
                if running['package_hash'] != record['package_hash']:
                    raise ValueError('运行服务与安装版本不一致，请先正常退出旧服务')
                connection = Path(running['connection'])
                call(read(connection), 'GET', '/capabilities')
                return connection
        if hashlib.sha256((root/'package-manifest.json').read_bytes()).hexdigest() != record['package_hash']:
            raise ValueError('安装版本发生变化，请重新安装')
        if __package__:
            from .setup import prepare
        else:
            from setup import prepare
        session = data/'sessions'/uuid.uuid4().hex
        prepared = prepare(root, session, record['settings'], model_key(data, record['settings']), installing=False)
        # 不依赖调用启动器所在位置；始终启动登记安装内的EXE。
        arguments = [str(root/'ai-cad.exe'), *prepared['command'][prepared['command'].index('service'):]]
        # 每次启动更换监听端口和凭据，同一安装仍能核对之前的任务回执。
        scope = hashlib.sha256(json.dumps([record['host'], record['package_hash']]).encode()).hexdigest()
        arguments.extend(['--task-root', str(data/'tasks'/scope)])
        with (session/'service.log').open('ab') as log:
            process = subprocess.Popen(arguments, env=prepared['environment'], stdout=log,
                stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        connection = session/'service/connection.json'
        write(process_file, {'pid': process.pid, 'package_hash': record['package_hash'], 'connection': str(connection)})
        deadline = time.monotonic()+20
        import winerror
        while not connection.exists():
            code=process.poll()
            if code==winerror.ERROR_ALREADY_EXISTS:
                raise ValueError('当前 Windows 会话已有其他 AI CAD 服务。请先保存任务，在原安装的维护窗口点击“正常停止服务”，再点击方向盘插件。')
            if code is not None or time.monotonic() >= deadline:
                raise ValueError('服务未就绪，请查看 '+str(session/'service.log'))
            time.sleep(.1)
        call(read(connection), 'GET', '/capabilities')
        return connection


def main():
    """插件日常入口；错误可见，关闭面板不会结束后台服务。"""
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installation', type=Path, required=True)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--document')
    args = parser.parse_args()
    try:
        connection = ensure_service(args.installation)
        root = Path(read(args.installation)['root'])
        command = [str(root/'ai-cad.exe'), 'panel', '--connection', str(connection),
            '--pid', str(args.pid), '--journals', str(args.installation.parent/'panel-journals')]
        if args.document:
            command.extend(['--document', args.document])
        log_path = connection.parent.parent / 'panel.log'
        with log_path.open('ab') as log:
            result = subprocess.call(command, creationflags=subprocess.CREATE_NO_WINDOW,
                                     stdout=log, stderr=subprocess.STDOUT)
        if result:
            raise ValueError(f'设计面板退出异常（{result}），请查看 {log_path}')
        return result
    except Exception as error:
        import tkinter as tk
        from tkinter import messagebox
        window = tk.Tk()
        window.title('AI CAD启动失败')
        window.attributes('-topmost', True)
        window.geometry('1x1')
        window.update()
        try:
            messagebox.showerror('AI CAD启动失败', str(error), parent=window)
        finally:
            window.destroy()
        return 1
