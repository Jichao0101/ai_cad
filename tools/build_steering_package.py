"""一键构建冻结目录包；不收录密钥、日志、许可设置和业务原始资产。"""
import argparse,hashlib,json,shutil,zipfile,subprocess,sys,uuid,time
from datetime import datetime
from pathlib import Path


RUNTIME_DATA = (
    'ai_cad/capabilities.json',
    'ai_cad/steering_wheel/section9_profile.json',
    'ai_cad/steering_wheel/section_pair_profiles.json',
    'ai_cad/steering_wheel/reference_rim_bridges.json',
)


def verify_release_files(names, extensions):
    """检查明文资源、源码和核心模块白名单。"""
    required = {'_internal/' + name.rpartition('.')[0].replace('.', '/') + '/' + Path(path).name
                for name, path in extensions.items()}
    private = {'.py', '.pyw', '.pyc', '.pyo', '.pyx', '.pxd', '.c', '.cc', '.cpp', '.cxx',
               '.h', '.hpp', '.hxx', '.inl', '.mk', '.obj', '.lib', '.pdb', '.spec', '.pem', '.key'}
    for name in names:
        path = Path(name)
        lower = path.as_posix().lower()
        if (path.suffix.lower() in private or path.name.lower().startswith(('.env', 'env.local', '.git'))
                or '.git' in lower.split('/') or 'cad_native' in lower.split('/')
                or lower.endswith('skill.md') or lower.startswith('skills/')
                or (lower.endswith('.json') and lower not in {'config/workflows.json', 'execution-manifest.json', 'package-manifest.json'})
                or (lower.startswith('_internal/ai_cad/') and name not in required)):
            raise ValueError('Private or unregistered build file: ' + name)
    if not required or required - set(names):
        raise ValueError('Missing compiled core module')


def verify_archive(executable, extensions):
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(str(executable))
    modules = archive.open_embedded_archive('PYZ.pyz').toc
    duplicates = set(modules).intersection(extensions)
    if duplicates:
        raise ValueError('Compiled modules also shipped as bytecode: ' + str(sorted(duplicates)))


def package_files(root):
    """交付仅含服务、共享客户端和登记流程；验收/调查程序留在源码仓。"""
    root=Path(root)
    selected=list((root/'src/ai_cad').rglob('*.py'))
    selected += [root/name for name in ['tools/compile_core.py','tools/ai-cad.spec','tools/build_steering_package.py','requirements-build.txt','pyproject.toml','requirements.txt',
        'clients/cli.py','clients/plugin_panel.py','clients/guide_selection.py','clients/caa/configure.py',
        'clients/entrypoint.py','clients/model_cli.py','clients/check_install.py','clients/setup.py','clients/installation.py',
        'clients/workflows.json','tools/check_steering_install.py',
        'clients/PACKAGE_README.md','tools/user_manual.py',
        'tools/guide_assets/launch.jpg', 'tools/guide_assets/armature.png',
        'skills/steering-wheel-design/SKILL.md']]
    selected += [root/'src'/name for name in RUNTIME_DATA]
    config=json.loads((root/'clients/workflows.json').read_text(encoding='utf-8'))
    selected += [(root/'clients'/relative).resolve() for relative in config['workflows'].values()]
    for source in selected:
        if not source.resolve().is_relative_to(root.resolve()) or not source.is_file():
            raise ValueError('Package source missing or outside repository: '+str(source))
    return sorted(set(selected))


def native_files(runtime):
    """仅收录本项目插件产物；CATIA系统库由目标标准V5安装提供。"""
    runtime = Path(runtime).resolve(strict=True)
    names = [
        'code/bin/AiCadClient.dll', 'code/bin/AiCadNativeRead.dll',
        'code/bin/AiCadNativeCommands.dll', 'code/dictionary/AICADClient.dico',
        'resources/msgcatalog/AiCadHeader.CATRsc',
        'resources/msgcatalog/AiCadHeader.CATNls',
        'resources/msgcatalog/AiCadAddin.CATNls',
        'resources/graphic/icons/normal/I_AiCadSteeringWheel.bmp',
    ]
    for name in names:
        source = runtime / name
        if not source.is_file() or not source.resolve().is_relative_to(runtime):
            raise ValueError('Native runtime file missing or outside runtime: '+name)
    return [(runtime/name, Path('native/win_b64')/name) for name in names]


def deploy_workflows(root, target):
    """将源码相对引用转换为交付布局；业务资产位置留给部署者映射。"""
    config=json.loads((root/'clients/workflows.json').read_text(encoding='utf-8'))
    deployed={'input_paths':{}}
    definitions = {}
    for name, relative in config['workflows'].items():
        source=(root/'clients'/relative).resolve(strict=True)
        if not source.is_relative_to(root/'src/ai_cad/steering_wheel/workflows'):
            raise ValueError('Workflow is outside registered workflow directory')
        flow=json.loads(source.read_text(encoding='utf-8'))
        definitions[name] = flow
        deployed['input_paths'][name]={}
        for identity, item in flow.get('external_objects',{}).items():
            # 不携带开发者的绝对路径；保留原始资产指纹和对象绑定。
            item['path']=''
            deployed['input_paths'][name][identity]='../inputs/'+identity+'.CATPart'
    (target/'config').mkdir(parents=True,exist_ok=True)
    (target/'config/workflows.json').write_text(json.dumps(deployed,ensure_ascii=False,indent=2),encoding='utf-8')
    return definitions


def freeze(root, work, target):
    if __package__ or __name__ != "__main__":
        from tools.compile_core import compile_core
    else:
        from compile_core import compile_core
    definitions = deploy_workflows(root, target)
    resources = {name:(root/'src'/name).read_bytes() for name in RUNTIME_DATA}
    resources['skill'] = (root/'skills/steering-wheel-design/SKILL.md').read_bytes()
    resources['workflows'] = json.dumps(definitions, ensure_ascii=False).encode('utf-8')
    extensions = compile_core(root, work, resources)
    spec = work/'ai-cad.spec'
    shutil.copyfile(root/'tools/ai-cad.spec', spec)
    (work/'freeze.json').write_text(json.dumps(dict(root=str(root), extensions=extensions)), encoding='utf-8')
    subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm', '--distpath',str(work/'dist'),
                    '--workpath',str(work/'pyinstaller'),str(spec)], cwd=root, check=True)
    verify_archive(work/'dist/ai-cad/ai-cad.exe', extensions)
    shutil.copytree(work/'dist/ai-cad',target,dirs_exist_ok=True)
    return extensions


def publish(target, output, staged_archive=None, archive=None):
    """发布和回退均有限重试；回退失败保留原错误及产物位置。"""
    def rename(source, destination):
        for attempt in range(5):
            try:
                source.rename(destination)
                return
            except PermissionError as error:
                if getattr(error, 'winerror', None) not in (5, 32) or attempt == 4:
                    raise
                # 发布时目录中的冻结二进制可能仍被占用。只等待当前改名，不重建。
                time.sleep((2, 5, 10, 15)[attempt])

    rename(target, output)
    if staged_archive:
        try:
            rename(staged_archive, archive)
        except OSError:
            try:
                rename(output, target)
            except OSError as rollback_error:
                print('Directory rollback failed: '+str(rollback_error)+
                      '; preserved directory: '+str(output)+
                      '; staged archive: '+str(staged_archive), file=sys.stderr, flush=True)
            raise


def main():
    root=Path(__file__).resolve().parents[1]
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--zip',action='store_true',help='Also create a ZIP containing only manifest-listed files')
    parser.add_argument('--with-native',action='store_true',
                        help='Build matching CAA DLLs from current sources; requires configured RADE')
    args=parser.parse_args()
    output=(args.output or root/'delivery'/datetime.now().strftime('steering-wheel-dev-%Y%m%d-%H%M%S')).resolve()
    if output==root or root.is_relative_to(output):raise ValueError('Output must not contain repository root')
    if output.exists():raise ValueError('Output already exists; use a new output directory')
    archive=output.with_name(output.name+'.zip') if args.zip else None
    if archive and archive.exists():raise ValueError('Archive already exists; use a new output directory')
    # 同盘暂存，全部检查和归档完成后才改名发布；失败产物留在building目录供诊断。
    target=output.with_name('.'+output.name+'.building-'+uuid.uuid4().hex)
    selected=package_files(root)  # 同时核对注册资源和源码范围。
    work=root/'build'/datetime.now().strftime('frozen-%Y%m%d-%H%M%S-%f')
    work.mkdir(parents=True,exist_ok=False)
    native=[]
    if args.with_native:
        native_work=work/'caa'
        subprocess.run([sys.executable,str(root/'clients/caa/prepare_build.py'),
                        '--workspace',str(native_work)],check=True)
        subprocess.run([str(root/'clients/caa/build.cmd'),str(native_work)],check=True)
        native=native_files(native_work/'win_b64')
    extensions = freeze(root, work, target)
    for source, relative in native:
        destination=target/relative;destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,destination)
    shutil.copyfile(root/'clients/PACKAGE_README.md',target/'README.md')
    if __package__ or __name__ != "__main__":
        from tools.user_manual import FILENAME, write_manual
    else:
        from user_manual import FILENAME, write_manual
    write_manual(target/'README.md', target/FILENAME, output.name)
    commands={
        'check.bat':[r'"ai-cad.exe" check'],
        'service.bat':[r'"ai-cad.exe" service --config "%~dp0config\workflows.json" --workspace "%~dp0runs\service" %*']}
    for name,lines in commands.items():
        text='\r\n'.join(['@echo off','pushd "%~dp0"',*lines,'set "RUN_EXIT=%ERRORLEVEL%"','popd','exit /b %RUN_EXIT%',''])
        (target/name).write_bytes(text.encode('ascii'))
    execution_files={path.relative_to(target).as_posix():hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in sorted(target.rglob('*')) if path.is_file() and
                     (path.name=='ai-cad.exe' or path.is_relative_to(target/'_internal') or
                      path.is_relative_to(target/'native'))}
    (target/'execution-manifest.json').write_text(json.dumps({'schema_version':1,'files':execution_files},indent=2),encoding='utf-8')
    # 从独立校验副本运行，避免Windows仍持有刚执行映像的句柄而阻止发布目录改名。
    validation=work/'validation'
    shutil.copytree(target,validation)
    subprocess.run([str(validation/'ai-cad.exe'),'check'],cwd=work,check=True)
    files={str(path.relative_to(target)).replace('\\','/'):hashlib.sha256(path.read_bytes()).hexdigest()
           for path in sorted(target.rglob('*')) if path.is_file()}
    verify_release_files(files, extensions)
    sources = {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in selected}
    source_data = json.dumps(sources, sort_keys=True).encode('utf-8')
    (work/'source-files.json').write_bytes(source_data)
    manifest={'release_status':'development_partial','format':'pyinstaller_onedir', 'compiled_modules':len(extensions),
              'acceptance_scope':'partial_sample_workflows_not_full_SOR','files':files,
              'source_index_sha256':hashlib.sha256(source_data).hexdigest(),
              'native_runtime_included':bool(native),
              'native_host_acceptance':'not_run_for_this_package',
              'known_gaps':['CAS workflow and real sample validation','HUB and attachment libraries','CAE material addition',
                            'Full business DS rules','Loft and spline strict analytic volume discrepancy','R34/V6/VDI and formal local host acceptance']}
    (target/'package-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    staged_archive=None
    if args.zip:
        staged_archive=target.with_name(target.name+'.zip')
        with zipfile.ZipFile(staged_archive,'x',compression=zipfile.ZIP_DEFLATED) as bundle:
            for name in [*files,'package-manifest.json']:bundle.write(target/name,name)
    publish(target,output,staged_archive,archive)
    print(json.dumps({'package':str(output),'files':len(files),'status':manifest['release_status'],'zip':str(archive) if archive else None}),flush=True)


if __name__=='__main__':main()
