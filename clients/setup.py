"""用户启动窗口：定位资源、配置本机服务及独立CATEnv，不编排CAD工序。"""
import argparse
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import uuid
from urllib.parse import urlparse
from urllib.error import HTTPError

if __package__:
    from .cli import call
else:
    from cli import call


def command(root, name, *arguments):
    """源码与冻结仅在进程入口处分流，业务命令保持一致。"""
    prefix = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, str(root/'clients/entrypoint.py')]
    return [*prefix, name, *map(str, arguments)]


def prepare(root, session, settings, key):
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
    if not settings['model'].strip(): raise ValueError('请填写Model名称')
    config = root/('config/workflows.json' if getattr(sys,'frozen',False) else 'clients/workflows.json')
    if not config.is_file(): raise ValueError('发行包工作流配置缺失')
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
        for name in ('base_env','settings_source'):
            if not settings.get(name) or not Path(settings[name]).exists():
                raise ValueError('安装插件需要选择正常标准V5的CATEnv和设置目录')
    session = Path(session).resolve()
    session.mkdir(parents=True,exist_ok=False)
    model_config={'endpoint':settings['endpoint'],'model':settings['model'],
                  'api_key_env':'AI_CAD_MODEL_API_KEY','skill':str(skill)}
    (session/'model.json').write_text(json.dumps(model_config,ensure_ascii=False,indent=2),encoding='utf-8')
    environment=os.environ.copy(); environment['AI_CAD_MODEL_API_KEY']=key
    args=command(root,'service','--config',config,'--workspace',session/'service','--model-config',session/'model.json')
    if settings['mode']=='cloud':args.append('--allow-cloud')
    return {'command':args,'environment':environment,'session':session,'catia':catia,'runtime':runtime,'native':native}


def stop_service(session, process):
    """仅请求本次服务正常退出；忙碌或结果不明时不终止进程。"""
    connection=json.loads((session/'service/connection.json').read_text(encoding='utf-8'))
    try:call(connection,'POST','/shutdown',{})
    except HTTPError as error:
        raise ValueError(json.loads(error.read()).get('error','服务拒绝退出')) from None
    process.wait(timeout=15)


def launch_task_panel(root, session, catia):
    """临时客户端只绑定已打开的标准V5，不启动宿主或创建CAD文档。"""
    import pythoncom
    from ai_cad import cad_session
    connection = session/'service/connection.json'
    call(json.loads(connection.read_text(encoding='utf-8')), 'GET', '/capabilities')
    pythoncom.CoInitialize()
    app = doc = None
    try:
        app = cad_session.connect()
        if Path(app.FullName).resolve() != (catia/'code/bin/CNEXT.exe').resolve():
            raise ValueError('当前CATIA与所选安装目录不一致')
        pids = cad_session.application_processes(app.FullName)
        if len(pids) != 1:
            raise ValueError('请仅保留一个标准CATIA V5会话')
        doc = app.ActiveDocument
        document = Path(doc.FullName)
        if not doc.Saved or not document.is_absolute() or not document.is_file():
            raise ValueError('请先在标准V5中保存并激活目标工作文档')
        binding = {'pid':pids[0], 'document':str(document.resolve())}
        cad_session.bound_connector(binding)()
    finally:
        app = doc = None
        pythoncom.CoUninitialize()
    with (session/'panel.log').open('ab') as log:
        return subprocess.Popen(command(root,'panel','--connection',connection,
            '--pid',binding['pid'],'--document',binding['document'],'--journals',session/'panel-journals'),
            stdout=log,stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)


def main():
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package-root',type=Path)
    args=parser.parse_args()
    root=(args.package_root or (Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1])).resolve()
    data=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'AI-CAD'
    window=tk.Tk();window.title('AI CAD — 启动设置');window.geometry('780x540')
    ttk.Label(window,text='选择标准CATIA V5并配置模型。启动服务不会自动建模或调用模型。',wraplength=740).pack(anchor='w',padx=15,pady=12)
    values={}
    def field(label,name,initial='',directory=False,file=False,secret=False):
        row=ttk.Frame(window);row.pack(fill='x',padx=15,pady=4)
        ttk.Label(row,text=label,width=22).pack(side='left')
        value=tk.StringVar(value=initial);values[name]=value
        ttk.Entry(row,textvariable=value,show='*' if secret else '').pack(side='left',fill='x',expand=True)
        if directory or file:
            def choose():
                selected=filedialog.askdirectory(parent=window,mustexist=True) if directory else filedialog.askopenfilename(parent=window)
                if selected:value.set(selected)
            ttk.Button(row,text='选择',command=choose).pack(side='left',padx=5)
    field('CATIA安装目录','catia',directory=True)
    field('模型Base URL','endpoint','http://127.0.0.1:11434/v1')
    field('Model名称','model')
    field('API Key（不保存）','key',secret=True)
    mode=tk.StringVar(value='local')
    row=ttk.Frame(window);row.pack(fill='x',padx=15,pady=5)
    ttk.Radiobutton(row,text='本地模型',variable=mode,value='local').pack(side='left')
    ttk.Radiobutton(row,text='开发公网模型（发送要求、意见和标量检查）',variable=mode,value='cloud').pack(side='left')
    ttk.Label(window,text='插件部署设置：继承正常标准V5环境；不会修改系统全局环境或许可。',wraplength=740).pack(anchor='w',padx=15,pady=8)
    field('正常V5 CATEnv文件','base_env',file=True)
    field('正常V5设置目录','settings_source',str(Path(os.environ.get('APPDATA',''))/'DassaultSystemes/CATSettings'),directory=True)
    status=tk.StringVar(value='请选择配置。包内缺少CAA DLL时将明确标记插件未安装。')
    ttk.Label(window,textvariable=status,wraplength=740).pack(anchor='w',padx=15,pady=12)
    events=queue.Queue();process=None;prepared=None;starting=False;panel=None
    buttons=ttk.Frame(window);buttons.pack(fill='x',padx=15)
    def start():
        nonlocal prepared,starting
        if process is not None and process.poll() is None:
            status.set('当前服务仍在运行，请勿重复启动。');return
        settings={k:v.get().strip() for k,v in values.items() if k!='key'};settings['mode']=mode.get()
        key=values['key'].get()
        try:prepared=prepare(root,data/'sessions'/uuid.uuid4().hex,settings,key)
        except Exception as error:status.set(str(error));return
        starting=True;start_button.config(state='disabled');values['key'].set('')
        def work():
            nonlocal process
            try:
                log=prepared['session']/'service.log'
                with log.open('wb') as stream:
                    process=subprocess.Popen(prepared['command'],env=prepared['environment'],stdout=stream,stderr=subprocess.STDOUT,
                                             creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
                prepared['environment'].pop('AI_CAD_MODEL_API_KEY',None)
                connection=prepared['session']/'service/connection.json'
                deadline=time.monotonic()+20
                while not connection.exists():
                    if process.poll() is not None or time.monotonic()>deadline:raise RuntimeError('服务未就绪；查看 '+str(log)+'，不要重复启动')
                    time.sleep(.1)
                if prepared['native']:
                    if not getattr(sys,'frozen',False):raise ValueError('插件安装需要冻结客户端；源码模式只验证服务')
                    result=subprocess.run(command(root,'configure','--client',sys.executable,'--catia',prepared['catia'],
                        '--base-env',settings['base_env'],'--settings-source',settings['settings_source'],
                        '--runtime',prepared['runtime'],'--connection',connection,'--output',prepared['session']/'host'),
                        capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
                    (prepared['session']/'configure.log').write_bytes(result.stdout+result.stderr)
                    if result.returncode:raise RuntimeError('独立CATEnv配置失败；服务仍运行，未安装插件')
                    events.put(('configured','独立CATEnv已配置；点击启动CATIA后仍需验证插件加载。'))
                else:events.put(('service','服务已启动；包内缺少匹配CAA DLL，插件未安装。连接文件：'+str(connection)))
            except Exception as error:events.put(('error',str(error)))
        threading.Thread(target=work,daemon=True).start()
    def launch_catia():
        subprocess.Popen([str(prepared['catia']/'code/bin/CATSTART.exe'),'-run','CNEXT','-env','AICAD',
                          '-direnv',str(prepared['session']/'host'),'-nowindow'],
                         creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        catia_button.config(state='disabled')
        status.set('已请求启动标准V5。进入CATIA点击方向盘插件；尚未证明DLL加载或命令执行通过。')
    start_button=ttk.Button(buttons,text='配置并启动服务',command=start);start_button.pack(side='left')
    catia_button=ttk.Button(buttons,text='启动CATIA',command=launch_catia,state='disabled');catia_button.pack(side='left',padx=8)
    def open_panel():
        if panel is not None and panel.poll() is None:
            status.set('任务面板已打开，请切换到该窗口。');return
        panel_button.config(state='disabled')
        def work():
            nonlocal panel
            try:
                panel=launch_task_panel(root,prepared['session'],prepared['catia'])
                events.put(('panel','已打开临时任务面板；它不代表CAA插件已加载。'))
            except Exception as error:events.put(('panel_error',str(error)))
        threading.Thread(target=work,daemon=True).start()
    panel_button=ttk.Button(buttons,text='打开临时任务面板',command=open_panel,state='disabled');panel_button.pack(side='left',padx=8)
    def stop(close_window=False):
        if panel is not None and panel.poll() is None:
            status.set('请先关闭临时任务面板，再退出服务或重新配置。');return
        stop_button.config(state='disabled');catia_button.config(state='disabled');panel_button.config(state='disabled')
        def work():
            try:
                stop_service(prepared['session'],process)
                events.put(('closed' if close_window else 'stopped','服务已正常退出，可修改配置后重新启动。'))
            except Exception as error:events.put(('stop_error',str(error)))
        threading.Thread(target=work,daemon=True).start()
    stop_button=ttk.Button(buttons,text='停止服务并重新配置',command=stop,state='disabled');stop_button.pack(side='left')
    def receive():
        nonlocal starting,process
        try:
            kind,message=events.get_nowait();status.set(message)
            starting=False
            if kind in {'stopped','closed'}:
                process=None;start_button.config(state='normal')
                if kind=='closed':window.destroy();return
            elif process is not None and process.poll() is None:
                stop_button.config(state='normal')
                if kind in {'service','configured','panel','panel_error','stop_error'}:panel_button.config(state='normal')
            if kind=='configured':catia_button.config(state='normal')
            if kind=='error' and (process is None or process.poll() is not None):start_button.config(state='normal')
        except queue.Empty:pass
        window.after(100,receive)
    def close():
        if starting:
            status.set('启动配置仍在执行，请等待结果后关闭。');return
        if process is not None and process.poll() is None:
            if messagebox.askokcancel('退出AI CAD服务','请求空闲服务正常退出并关闭窗口；如仍有CAD或模型请求，将保留窗口与服务。',parent=window):stop(True)
            return
        window.destroy()
    window.protocol('WM_DELETE_WINDOW',close);window.after(100,receive);window.mainloop()


if __name__=='__main__':main()
