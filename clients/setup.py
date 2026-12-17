"""产品安装维护窗口；日常由CATIA插件启动服务和设计面板。"""
import argparse
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
from urllib.parse import urlparse

def command(root, name, *arguments):
    """源码与冻结仅在进程入口处分流，业务命令保持一致。"""
    prefix = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, str(root/'clients/entrypoint.py')]
    return [*prefix, name, *map(str, arguments)]


def plugin_environment(settings):
    """继承所选安装的唯一CATEnv及其设置；手动覆盖保留，不扫描其他CATIA安装。"""
    result = dict(settings)
    catia = Path(settings['catia']).resolve(strict=True)
    if (catia/'win_b64/code/bin/CATSTART.exe').is_file(): catia /= 'win_b64'
    def read_env(path):
        return dict(line.split('=', 1) for line in path.read_text(encoding='utf-8-sig').splitlines()
                    if '=' in line and not line.lstrip().startswith('#'))
    if not result.get('base_env'):
        directories = {Path(os.environ.get('PROGRAMDATA', 'C:/ProgramData'))/'DassaultSystems/CATEnv',
                       Path(catia.anchor)/'ProgramData/DassaultSystems/CATEnv', catia.parent/'CATEnv'}
        matches = []
        for directory in sorted(directories):
            for path in sorted(directory.glob('CATIA*.txt')):
                env = read_env(path)
                locations = env.get('CATInstallPath', '').split(';')
                if any(value and Path(os.path.expandvars(value)).resolve() == catia for value in locations):
                    matches.append(path)
        if len(matches) != 1:
            raise ValueError('无法唯一确定所选CATIA的CATEnv，请在高级选项指定正常V5的CATEnv文件')
        result['base_env'] = str(matches[0])
    env = read_env(Path(result['base_env']))
    if not result.get('settings_source'):
        value = env.get('CATUserSettingPath', '')
        for token, variable in [('CSIDL_APPDATA','APPDATA'), ('CSIDL_LOCAL_APPDATA','LOCALAPPDATA')]:
            if value.startswith(token): value = os.environ.get(variable, '') + value[len(token):]
        value = os.path.expandvars(value)
        path = Path(value)
        if not value or ';' in value or not path.is_absolute() or not path.is_dir():
            raise ValueError('CATEnv中的设置目录无法使用，请在高级选项指定正常V5的CATSettings目录')
        result['settings_source'] = str(path)
    return result


def prepare(root, session, settings, key, *, installing=True):
    """只生成非敏感配置与子进程环境；凭据不落盘或进入命令行。"""
    root = Path(root).resolve(strict=True)
    if settings['mode'] not in {'local','cloud'}:raise ValueError('请选择本地或开发公网模式')
    catia = Path(settings['catia']).resolve(strict=True)
    if (catia/'win_b64/code/bin/CATSTART.exe').is_file(): catia /= 'win_b64'
    if not (catia/'code/bin/CATSTART.exe').is_file(): raise ValueError('请选择包含win_b64的CATIA目录或win_b64目录')
    address = urlparse(settings['endpoint'])
    if not address.hostname or address.username or address.password or address.query or address.fragment:
        raise ValueError('模型Base URL格式不正确')
    local = address.hostname in {'localhost', '127.0.0.1', '::1'}
    if address.scheme not in {'http','https'} or (not local and (settings['mode'] != 'cloud' or address.scheme != 'https')):
        raise ValueError('本地模式只使用回环地址；公网模式须明确选择并使用HTTPS')
    if local and settings['mode']=='cloud':
        raise ValueError('回环地址请选择本地模型。开发公网模型请填写对应的 HTTPS 地址。')
    if not settings['model'].strip(): raise ValueError('请填写Model名称')
    config = root/('config/workflows.json' if (root/'package-manifest.json').exists() or getattr(sys,'frozen',False) else 'clients/workflows.json')
    if not config.is_file(): raise ValueError('发行包工作流配置缺失')
    if getattr(sys, 'frozen', False):
        from ai_cad.resources import SKILL_ID
        skill = SKILL_ID
    else:
        skill = root/'skills/steering-wheel-design/SKILL.md'
        if not skill.is_file(): raise ValueError('发行包Skill缺失')
    runtime = root/'native/win_b64'
    native = runtime.exists()
    if native:
        required=('code/bin/AiCadClient.dll','code/bin/AiCadNativeRead.dll','code/bin/AiCadNativeCommands.dll',
                  'code/dictionary/AICADClient.dico','resources/msgcatalog/AiCadHeader.CATRsc',
                  'resources/msgcatalog/AiCadHeader.CATNls','resources/msgcatalog/AiCadAddin.CATNls',
                  'resources/graphic/icons/normal/I_AiCadSteeringWheel.bmp')
        if any(not (runtime/name).is_file() for name in required):
            raise ValueError('CAA运行文件不完整，插件未安装')
        for name in ('base_env','settings_source') if installing else ():
            if not settings.get(name) or not Path(settings[name]).exists():
                raise ValueError('安装插件需要选择正常标准V5的CATEnv和设置目录')
    session = Path(session).resolve()
    session.mkdir(parents=True,exist_ok=False)
    model_config={'endpoint':settings['endpoint'],'model':settings['model'],
                  'api_key_env':'AI_CAD_MODEL_API_KEY','skill':str(skill)}
    (session/'model.json').write_text(json.dumps(model_config,ensure_ascii=False,indent=2),encoding='utf-8')
    environment=os.environ.copy()
    for name in ('AI_CAD_MODEL_API_KEY','QWEN_API_KEY','DASHSCOPE_API_KEY'):
        environment.pop(name, None)
    if settings['mode']=='cloud' and key:
        environment['AI_CAD_MODEL_API_KEY']=key
    args=command(root,'service','--config',config,'--workspace',session/'service','--model-config',session/'model.json')
    if settings['mode']=='cloud':args.append('--allow-cloud')
    return {'command':args,'environment':environment,'session':session,'catia':catia,'runtime':runtime,'native':native}


def main():
    """维护窗口不拥有设计服务生命周期；日常从CATIA插件进入。"""
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    if __package__:
        from . import installation
    else:
        import installation
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package-root', type=Path)
    args = parser.parse_args()
    root = (args.package_root or (Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1])).resolve()
    data = Path(os.environ.get('LOCALAPPDATA', str(Path.home())))/'AI-CAD'
    registration = data/'installation.json'
    retained = data/'retained-settings.json'
    existing = installation.read(registration) if registration.exists() else None
    defaults = existing['settings'] if existing else (installation.read(retained) if retained.exists() else {})
    manifest = root/'package-manifest.json'
    version = installation.read(manifest).get('version') if manifest.is_file() else None
    window = tk.Tk(); window.title('AI CAD — 安装与维护'); window.geometry('850x495')
    def version_text(current):
        installed = (current.get('version') or '旧版（未登记版本号）') if current else '未安装'
        return f"安装包  {version or '开发版'}       已安装  {installed}"
    versions = tk.StringVar(value=version_text(existing))
    ttk.Label(window, textvariable=versions).pack(anchor='w', padx=15, pady=(12,0))
    ttk.Label(window, text='安装整套产品并配置插件。日常使用：启动配置过的CATIA → 点击方向盘插件。', wraplength=800).pack(anchor='w', padx=15, pady=12)
    values = {}
    def field(label, name, initial='', directory=False, file=False, secret=False, parent=None):
        row = ttk.Frame(parent or window); row.pack(fill='x', padx=15, pady=4)
        ttk.Label(row, text=label, width=23).pack(side='left')
        value = tk.StringVar(value=defaults.get(name, initial)); values[name] = value
        entry = ttk.Entry(row, textvariable=value, show='*' if secret else '')
        entry.pack(side='left', fill='x', expand=True)
        if directory or file:
            def choose():
                selected = filedialog.askdirectory(parent=window, mustexist=False) if directory else filedialog.askopenfilename(parent=window)
                if selected: value.set(selected)
            ttk.Button(row, text='选择', command=choose).pack(side='left')
        return entry
    field('标准CATIA安装目录', 'catia', directory=True)
    field('模型Base URL', 'endpoint', 'http://127.0.0.1:11434/v1')
    field('Model名称', 'model')
    key_field = field('API Key（仅开发公网）', 'key', secret=True)
    mode = tk.StringVar(value=defaults.get('mode', 'local'))
    def refresh_key(*_):
        if mode.get()=='local':
            values['key'].set('')
        key_field.configure(state='normal' if mode.get()=='cloud' else 'disabled')
    mode.trace_add('write', refresh_key)
    refresh_key()
    row = ttk.Frame(window); row.pack(fill='x', padx=15, pady=5)
    ttk.Radiobutton(row, text='本地模型', variable=mode, value='local').pack(side='left')
    ttk.Radiobutton(row, text='开发公网模型', variable=mode, value='cloud').pack(side='left')
    advanced_box = ttk.Frame(window); advanced_box.pack(fill='x', pady=5)
    advanced = ttk.Frame(advanced_box)
    expanded = tk.BooleanVar(value=False)
    def toggle_advanced():
        window.geometry('850x625' if expanded.get() else '850x495')
        if expanded.get(): advanced.pack(fill='x')
        else: advanced.pack_forget()
    ttk.Checkbutton(advanced_box, text='高级选项：安装位置与插件环境', variable=expanded,
                    command=toggle_advanced).pack(anchor='w', padx=15)
    field('产品安装目录', 'destination', existing['root'] if existing else str(data.parent/'Programs/AI-CAD'),
          directory=True, parent=advanced)
    native = (root/'native/win_b64').exists() or bool(existing and existing['plugin_configured'])
    if native:
        field('CATEnv（空白自动继承）', 'base_env', file=True, parent=advanced)
        field('设置目录（空白自动继承）', 'settings_source', directory=True, parent=advanced)
        ttk.Label(advanced, text='默认继承所选CATIA的CATEnv及其设置目录；仅无法确定或需要覆盖时填写。',
                  wraplength=800).pack(anchor='w', padx=15)
    else:
        # 无插件的发行包不要求用户提供不会消费的CATEnv路径。
        for name in ('base_env', 'settings_source'):
            values[name] = tk.StringVar(value=defaults.get(name, ''))
    clear = tk.BooleanVar(value=False)
    ttk.Checkbutton(window, text='卸载时清除模型配置和保存的Key（业务模型、报告始终保留）', variable=clear).pack(anchor='w', padx=15, pady=10)
    operation = installation.package_action(root, existing)
    hint = {'升级产品':'检测到不同版本。关闭设计面板和 CATIA，点击“升级产品”。将自动停止空闲服务，保留模型配置和成果。',
            '修复产品':'已安装当前版本。文件缺失或损坏时可点击“修复产品”。',
            None:'如需维护，请打开另行解压的新安装包。'}
    status = tk.StringVar(value=hint.get(operation, '') if existing else
                         ('尚未安装：选择CATIA并填写模型配置，安装时自动继承插件环境并保存配置。' if native else
                          '本包仅安装服务，不含CAA插件。选择CATIA和模型即可，安装位置默认使用用户目录。'))
    ttk.Label(window, textvariable=status, wraplength=800).pack(anchor='w', padx=15, pady=10)
    events = queue.Queue(); busy = False; controls = []
    def work(action):
        nonlocal busy
        if busy: return
        busy = True
        status.set('正在处理，请稍候……')
        for control in controls: control.config(state='disabled')
        def run():
            try: events.put((True, action()))
            except Exception as error: events.put((False, str(error)))
        threading.Thread(target=run, daemon=True).start()
    def install():
        current = installation.read(registration) if registration.exists() else None
        operation = installation.package_action(root, current)
        if not operation: return
        if current and not messagebox.askyesno(operation,
                '请先保存工作，关闭设计面板和 CATIA。将正常停止空闲服务，更新原安装目录和插件入口，保留模型配置和业务文件。继续？', parent=window):
            return
        settings = {k:v.get().strip() for k,v in values.items() if k not in {'key','destination'}}
        settings['mode'] = mode.get()
        key = values['key'].get(); destination = values['destination'].get()
        def action():
            if current:
                result = installation.install(root, current['root'], data, current['settings'], '',
                                              replace_hash=current['package_hash'])
                extra = ' 已保留改动文件：'+result['preserved_files'] if result.get('preserved_files') else ''
                return operation+'成功。'+('请点击“启动已配置CATIA”。' if result['plugin_configured'] else '')+extra
            result = installation.install(root, destination, data, settings, key)
            return '产品已安装；插件环境已配置，使用“启动已配置CATIA”。' if result['plugin_configured'] else '服务产品已安装；本包无CAA，插件未安装。'
        work(action)
    def configure_model():
        settings = {k:v.get().strip() for k,v in values.items() if k not in {'key','destination'}}
        settings['mode'] = mode.get(); key = values['key'].get()
        work(lambda: installation.configure_model(data, settings, key))
    def remove():
        erase = clear.get()
        if messagebox.askyesno('卸载AI CAD', '请关闭设计面板和 CATIA。将正常停止空闲服务，移除本产品及插件入口，保留业务文件。继续？', parent=window):
            work(lambda: '已卸载；保留的改动程序文件：'+str(installation.uninstall(data, erase)))
    def stop():
        work(lambda: installation.stop(data))
    def launch_catia():
        try:
            record = installation.read(registration)
            if not record['plugin_configured']: raise ValueError('当前包未配置CAA插件')
            catia = Path(record['settings']['catia'])
            if (catia/'win_b64').is_dir(): catia /= 'win_b64'
            subprocess.Popen([str(catia/'code/bin/CATSTART.exe'), '-run', 'CNEXT', '-env', 'AICAD', '-direnv', record['host'], '-nowindow'], creationflags=subprocess.CREATE_NO_WINDOW)
            status.set('已请求启动配置过的标准V5；日后也可使用用户数据目录内的CATIA快捷方式。')
        except Exception as error: status.set(str(error))
    row = ttk.Frame(window); row.pack(fill='x', padx=15, pady=8)
    for text, action in [('安装产品', install), ('保存模型配置', configure_model), ('正常停止服务', stop), ('卸载产品', remove), ('启动已配置CATIA', launch_catia)]:
        button = ttk.Button(row, text=text, command=action); button.pack(side='left', padx=3); controls.append(button)
    def refresh_controls():
        current = installation.read(registration) if registration.exists() else None
        installed = bool(current)
        versions.set(version_text(current))
        action = installation.package_action(root, current)
        configured = installed and current.get('plugin_configured', False)
        controls[0].config(text=action or '修复产品')
        for control in controls:
            label = control.cget('text')
            enabled = not busy and (bool(action) if control is controls[0] else installed)
            if label == '启动已配置CATIA': enabled = not busy and configured and action != '升级产品'
            control.config(state='normal' if enabled else 'disabled')
    refresh_controls()
    def receive():
        nonlocal busy
        try:
            ok, message = events.get_nowait(); status.set(message); busy = False
            if ok:
                values['key'].set('')
                if registration.exists():
                    saved = installation.read(registration)['settings']
                    for name in ('base_env','settings_source'):
                        values[name].set(saved.get(name, ''))
            refresh_controls()
            if not ok: messagebox.showerror('操作未完成', message, parent=window)
        except queue.Empty: pass
        window.after(100, receive)
    def close():
        if busy: status.set('维护操作尚未完成，请等待。'); return
        window.destroy()
    window.protocol('WM_DELETE_WINDOW', close); window.after(100, receive); window.mainloop()


if __name__ == '__main__': main()
