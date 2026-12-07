"""按白名单生成独立开发包；不收录Agent、密钥、日志和业务原始资产。"""
import argparse,hashlib,json,shutil,zipfile
from datetime import datetime
from pathlib import Path


def package_files(root):
    """交付仅含服务、共享客户端和登记流程；验收/调查程序留在源码仓。"""
    root=Path(root)
    selected=list((root/'src/ai_cad').rglob('*.py'))
    selected += [root/name for name in ['pyproject.toml','requirements.txt','src/ai_cad/capabilities.json',
        'clients/cli.py','clients/workflows.json','tools/check_steering_install.py',
        'skills/steering-wheel-design/SKILL.md']]
    selected += [root/'src/ai_cad/steering_wheel'/name for name in (
        'section9_profile.json', 'section_pair_profiles.json',
        'section_sources.json', 'reference_rim_bridges.json')]
    config=json.loads((root/'clients/workflows.json').read_text(encoding='utf-8'))
    selected += [(root/'clients'/relative).resolve() for relative in config['workflows'].values()]
    for source in selected:
        if not source.resolve().is_relative_to(root.resolve()) or not source.is_file():
            raise ValueError('Package source missing or outside repository: '+str(source))
    return sorted(set(selected))


def main():
    root=Path(__file__).resolve().parents[1]
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--zip',action='store_true',help='Also create a ZIP containing only manifest-listed files')
    args=parser.parse_args()
    target=(args.output or root/'delivery'/datetime.now().strftime('steering-wheel-dev-%Y%m%d-%H%M%S')).resolve()
    if target==root or root.is_relative_to(target):raise ValueError('Output must not contain repository root')
    selected=package_files(root)
    target.mkdir(parents=True,exist_ok=False)
    for source in selected:
        destination=target/source.relative_to(root);destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,destination)
    shutil.copyfile(root/'clients/PACKAGE_README.md',target/'README.md')
    commands={
        'install.bat':['python -m venv .venv','if errorlevel 1 exit /b 1',r'".venv\Scripts\python.exe" -m pip install -r requirements.txt -e .'],
        'check.bat':[r'".venv\Scripts\python.exe" -X utf8 tools\check_steering_install.py'],
        'service.bat':[r'".venv\Scripts\python.exe" -X utf8 -m ai_cad.server --config clients\workflows.json --workspace runs\service']}
    for name,lines in commands.items():
        text='\r\n'.join(['@echo off','pushd "%~dp0"',*lines,'set "RUN_EXIT=%ERRORLEVEL%"','popd','exit /b %RUN_EXIT%',''])
        (target/name).write_bytes(text.encode('ascii'))
    files={str(path.relative_to(target)).replace('\\','/'):hashlib.sha256(path.read_bytes()).hexdigest()
           for path in sorted(target.rglob('*')) if path.is_file()}
    manifest={'release_status':'development_partial','acceptance_scope':'partial_sample_workflows_not_full_SOR','files':files,
              'known_gaps':['CAS workflow and real sample validation','HUB and attachment libraries','CAE material addition',
                            'Full business DS rules','Loft and spline strict analytic volume discrepancy','R34/V6/VDI and formal local host acceptance']}
    (target/'package-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    archive=None
    if args.zip:
        archive=target.with_name(target.name+'.zip')
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as bundle:
            for name in [*files,'package-manifest.json']:bundle.write(target/name,name)
    print(json.dumps({'package':str(target),'files':len(files),'status':manifest['release_status'],'zip':str(archive) if archive else None}),flush=True)


if __name__=='__main__':main()
