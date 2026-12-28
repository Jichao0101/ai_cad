"""一键构建冻结目录包；不收录密钥、日志、许可设置和业务原始资产。"""
import argparse,hashlib,json,shutil,zipfile,subprocess,sys,uuid
from datetime import datetime
from pathlib import Path


def verify_release_files(names, extensions):
    """检查明文资源、源码和核心模块白名单。"""
    required = {'_internal/' + name.rpartition('.')[0].replace('.', '/') + '/' + Path(path).name
                for name, path in extensions.items()}
    private = {'.py', '.pyw', '.pyc', '.pyo', '.pyx', '.pxd', '.c', '.cc', '.cpp', '.cxx',
               '.h', '.hpp', '.hxx', '.inl', '.mk', '.obj', '.lib', '.pdb', '.spec', '.pem', '.key', '.catpart', '.catproduct', '.stp', '.step', '.sqlite', '.log'}
    for name in names:
        path = Path(name)
        lower = path.as_posix().lower()
        if name=="_internal/certifi/cacert.pem":
            import certifi
            ca = Path(certifi.where()).read_bytes()
            if b"PRIVATE KEY" in ca or names[name]!=hashlib.sha256(ca).hexdigest():
                raise ValueError("Unexpected CA bundle")
            continue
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

def main():
    from compile_core import compile_core
    import re
    parser=argparse.ArgumentParser()
    parser.add_argument("--version",default="2.0.0")
    args=parser.parse_args()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",args.version):
        parser.error("需要三段数字版号")
    root=Path(__file__).resolve().parents[1]
    out=root/"delivery"
    out.mkdir(exist_ok=True)
    archive=out/("AI_CAD_v"+args.version+"_"+datetime.now().strftime("%Y%m%d")+".zip")
    if archive.exists():
        raise FileExistsError(archive)
    work=root/"runs"/("release-"+uuid.uuid4().hex[:10])
    work.mkdir(parents=True)
    print(work,flush=True)
    subprocess.run(["powershell.exe","-NoProfile","-ExecutionPolicy","Bypass","-File",
                    str(root/"clients/caa/build.ps1"),"-Output",str(work/"caa")],check=True,cwd=root)
    resources={"skill":(root/"skills/cad_design/SKILL.md").read_bytes()}
    for pkg,files in {"ai_cad/domain/steering_wheel":("armature","checks"),
                      "ai_cad/workflow/nodes/steering_wheel/catia":("reference_rim_bridges",
                      "section9_profile","section_pair_profiles")}.items():
        for name in files:
            key=pkg+"/"+name+".json"
            resources[key]=(root/"src"/key).read_bytes()
    compiled=compile_core(root,work,resources)
    spec=work/"ai-cad.spec"
    shutil.copyfile(root/"packaging/ai-cad.spec",spec)
    (work/"freeze.json").write_text(json.dumps(dict(root=str(root),extensions=compiled)),encoding="utf8")
    subprocess.run([sys.executable,"-m","PyInstaller","--distpath",str(work/"dist"),
                    "--workpath",str(work/"freeze"),str(spec)],cwd=root,check=True)
    target=work/"dist/ai-cad"
    verify_archive(target/"ai-cad.exe",compiled)
    for p,rel in native_files(work/"caa/win_b64"):
        (target/rel).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(p,target/rel)
    from user_manual import write_manual
    write_manual(root/"packaging/用户指南.md",target/"用户指南.pdf",archive.stem)
    subprocess.run([str(target/"ai-cad.exe"),"verify"],cwd=work,timeout=75,check=True)
    finalize(work,target,archive,args.version,compiled)


def finalize(work,target,archive,version,compiled):
    files={p.relative_to(target).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
           for p in target.rglob("*") if p.is_file()}
    verify_release_files(files,compiled)
    manifest=dict(version=version,files=files,compiled_modules=len(compiled),status="development")
    (target/"package-manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf8")
    temp=work/"release.zip"
    with zipfile.ZipFile(temp,"x",compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted([*files,"package-manifest.json"]):
            z.write(target/name,name)
    with zipfile.ZipFile(temp) as z:
        for name,sha in files.items():
            if hashlib.sha256(z.read(name)).hexdigest()!=sha:
                raise ValueError(name)
    temp.rename(archive)
    print(archive,len(files),len(compiled))


if __name__=="__main__":
    main()
