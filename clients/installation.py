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
    # WMI只查询进程，不创建CATIA自动化实例。
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    service = None
    try:
        service = win32com.client.GetObject('winmgmts:')
        if list(service.ExecQuery("SELECT ProcessId FROM Win32_Process WHERE Name='CNEXT.exe'")):
            raise ValueError('请先关闭CATIA，再安装或卸载插件')
        _stop_locked(data)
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


def package_action(source, current):
    """旧安装可能没有版本字段，使用已登记的发行包哈希区分同包与新包。"""
    if not current:
        return '安装产品'
    manifest = Path(source)/'package-manifest.json'
    if not manifest.is_file() or Path(source).resolve() == Path(current['root']).resolve():
        return None
    if hashlib.sha256(manifest.read_bytes()).hexdigest() == current['package_hash']:
        return '修复产品'
    return '升级产品'


@contextmanager
def _replace_files(source, root, data, records, old):
    """只替换登记文件。发布失败时恢复旧程序、快捷方式、密钥和登记。"""
    previous = old['files'] if old else {}
    backup = root.parent/('.ai-cad-rollback-'+uuid.uuid4().hex)
    moved, copied, parents = [], [], set()
    saved = [data/name for name in ('installation.json', 'CATIA - AI CAD.lnk', 'model-key.dpapi')]
    if old and old['plugin_configured']:
        host = Path(old['host']).resolve()
        if host.parent != data/'hosts':
            raise ValueError('插件环境路径不属于本安装')
        saved += [host/'launch.cmd', host/'AICAD.txt']
    original = {p:p.read_bytes() if p.exists() else None for p in saved}
    for name in records.keys() | previous.keys():
        path = _owned(root, name)
        if path.name.lower() in ('.env.local', 'env.local') or path.is_symlink():
            raise ValueError('不可替换本地文件：'+name)
        if name in records and name not in previous and path.exists():
            raise ValueError('该位置有未登记的用户文件，请先移出：'+name)
    preserved = []
    try:
        for name, digest in previous.items():
            path = _owned(root, name)
            if not path.is_file():
                continue
            changed = hashlib.sha256(path.read_bytes()).hexdigest() != digest
            if changed and name not in records:
                continue
            target = _owned(backup, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            path.rename(target)
            moved.append((path, target))
            if changed:
                preserved.append(target)
        for name, digest in records.items():
            target = _owned(root, name)
            parents.update(p for p in target.parents if p.is_relative_to(root) and not p.exists())
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as output:
                copied.append(target)
                output.write(_owned(source,name).read_bytes())
            if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                raise ValueError('安装副本校验失败：'+name)
        yield backup if preserved else None
    except Exception:
        for path in reversed(copied):
            path.unlink(missing_ok=True)
        for path, target in reversed(moved):
            target.rename(path)
        for path, original_bytes in original.items():
            if original_bytes is None:
                path.unlink(missing_ok=True)
            elif not path.exists() or path.read_bytes() != original_bytes:
                path.write_bytes(original_bytes)
        for directory in sorted(parents,key=lambda p:len(p.parts),reverse=True):
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
        raise
    else:
        for _, target in moved:
            if target not in preserved:
                try:
                    target.unlink()
                except OSError:
                    pass  # 已发布完成，锁定的备份留在独立目录。
    finally:
        for directory in sorted({p for _, t in moved for p in t.parents if p.is_relative_to(backup)},
                                key=lambda p:len(p.parts),reverse=True):
            try:
                directory.rmdir()
            except OSError:
                pass


def install(source, destination, data, settings, key, *, replace_hash=None):
    """用户明确选择升级或修复后，按现有安装登记原位维护。"""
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
        old = read(data/'installation.json') if (data/'installation.json').exists() else None
        if old:
            if not replace_hash or old['package_hash'] != replace_hash or Path(old['root']).resolve() != destination:
                raise ValueError('已有安装，请使用升级或修复功能并保留原安装位置。')
            if settings != old['settings'] or key.strip():
                raise ValueError('维护时保留已登记配置，请单独保存模型配置。')
            if old['plugin_configured'] and not (source/'native/win_b64').is_dir():
                raise ValueError('当前包缺少 CATIA 插件，请使用含插件的安装包。')
        elif replace_hash:
            raise ValueError('安装登记已变化，请重新打开安装程序。')
        elif destination.exists():
            # Older uninstallers can leave empty folders from earlier releases.
            # Walk without following junctions or silently skipping unreadable entries.
            pending = [destination]
            while pending:
                entry = pending.pop()
                if entry.is_symlink() or entry.is_junction() or not entry.is_dir():
                    raise ValueError(f'安装目录 {destination} 中有未登记文件或链接，已保留。请在高级选项中选择空目录。')
                pending.extend(entry.iterdir())
        if not old and not key.strip():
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
        if old and old.get('version') and manifest.get('version'):
            if tuple(map(int,manifest['version'].split('.'))) < tuple(map(int,old['version'].split('.'))):
                raise ValueError('当前安装包版本较低，请使用相同或更新版本。')
        _require_idle(data)
        with _replace_files(source, destination, data, records, old) as backup:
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
                if old and old['plugin_configured']:
                    # 保持桌面上已复制的快捷方式和原用户 CATSettings 有效。
                    stable = Path(old['host']).resolve()
                    if (stable/'settings').is_dir():
                        env = (host/'AICAD.txt').read_text(encoding='utf-8').replace(str(host), str(stable))
                        (stable/'AICAD.txt').write_text(env, encoding='utf-8')
                        shutil.copyfile(host/'launch.cmd', stable/'launch.cmd')
                        for name in ('AICAD.txt', 'launch.cmd'):
                            (host/name).unlink()
                        host = stable
                _shortcut(data, prepared['catia'], host)
            _store_key(data, settings, key)
            registration = {'schema_version': 1, 'root': str(destination), 'files': records,
                'settings': settings, 'host': str(host), 'plugin_configured': prepared['native'],
                'package_hash': records['package-manifest.json']}
            registration['version'] = manifest.get('version')
            if backup:
                registration['preserved_files'] = str(backup)
            write(data/'installation.json', registration)
            return registration


def uninstall(data, clear_settings=False):
    """按安装清单删除未改动程序；保留业务产物、日志和未知/改动文件。"""
    data = Path(data).resolve()
    with maintenance_lock(data):
        _require_idle(data)
        record = read(data/'installation.json'); root = Path(record['root']).resolve()
        if Path(sys.executable).resolve().is_relative_to(root):
            raise ValueError('请从另行解压的新版安装包运行维护程序，不能删除正在运行的程序')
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
        return _stop_locked(data)


def _stop_locked(data):
    process_file = data/'service-process.json'
    import win32process
    if not process_file.exists() or read(process_file)['pid'] not in win32process.EnumProcesses():
        return '服务未运行。'
    process = read(process_file)
    registration = read(data/'installation.json')
    import win32api
    handle = win32api.OpenProcess(0x410, False, process['pid'])
    try:
        executable = Path(win32process.GetModuleFileNameEx(handle, 0)).resolve()
    finally:
        handle.Close()
    if executable != (Path(registration['root'])/'ai-cad.exe').resolve():
        # PID 已被其他进程复用。仅清除失效登记，不向其他进程发请求。
        process_file.unlink()
        return '旧服务已退出。'
    connection = Path(process['connection']).resolve()
    if (process.get('package_hash') != registration.get('package_hash')
            or not connection.is_relative_to(data/'sessions')):
        raise ValueError('无法核对运行服务的安装身份，已保留现有安装。')
    try:
        call(read(connection), 'POST', '/shutdown', {})
    except Exception as error:
        raise ValueError('服务正在执行任务或暂时无法连接。请等待任务结束并关闭设计面板后重试，未强制终止。') from error
    deadline = time.monotonic()+15
    while process['pid'] in win32process.EnumProcesses():
        if time.monotonic() >= deadline: raise ValueError('服务尚未退出，未强制终止')
        time.sleep(.1)
    process_file.unlink(missing_ok=True)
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
