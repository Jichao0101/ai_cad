"""在隔离工作目录编译核心。运行时只发布 .pyd，不把中间文件写回源码树。"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import zlib


def pack_assets(resources):
    # 分段避免超过 MSVC 字符串字面量上限。压缩封装不依赖随包分发的解密密钥。
    lines = ['import hashlib, zlib', '_records = {']
    for name, raw in sorted(resources.items()):
        packed = zlib.compress(raw, level=9)
        chunks = [packed[i:i+2048] for i in range(0, len(packed), 2048)]
        lines.append(f'    {name!r}: ({hashlib.sha256(raw).hexdigest()!r}, {chunks!r}),')
    lines.append("""}

def read(name):
    digest, chunks = _records[name]
    raw = zlib.decompress(b''.join(chunks))
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('Invalid embedded resource')
    return raw.decode('utf-8')
""")
    return '\n'.join(lines)


def compile_core(root, work, resources):
    import subprocess
    stage = work/'cython'
    package = stage/'ai_cad'
    package.mkdir(parents=True)
    for source in (root/'src/ai_cad').rglob('*.py'):
        relative = source.relative_to(root/'src'/'ai_cad')
        if not (relative.parts[:2] in {('domain','steering_wheel'),('workflow','nodes')} or
                relative.as_posix() in {'agent/design_request.py','core/executor.py','bootstrap/armature.py',
                                        'backends/catia/native_bridge.py','backends/catia/feature_access.py',
                                        'application/armature_report.py','application/engineering_report.py'}):
            continue
        dest = stage/source.relative_to(root/'src')
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
    (package/'_assets.py').write_text(pack_assets(resources), encoding='utf-8')
    subprocess.run([sys.executable, str(Path(__file__).resolve())], cwd=stage, check=True)
    return json.loads((stage/'extensions.json').read_text(encoding='utf-8'))


def build():
    from Cython.Build import cythonize
    from Cython.Compiler import Options
    from setuptools import Extension, setup
    Options.docstrings = False
    modules = {'.'.join(p.with_suffix('').parts): p for p in sorted(Path('ai_cad').rglob('*.py'))
               if p.name != '__init__.py'}
    jobs = min(4, os.cpu_count() or 1)
    extensions = [Extension(name, [str(p)], extra_compile_args=['/GL-', '/Od' if name.endswith('.cad_execution') else '/O1', '/utf-8'])
                  for name, p in modules.items()]
    compiled = cythonize(extensions, compiler_directives=dict(language_level=3, binding=True,
                         annotation_typing=False, infer_types=False, emit_code_comments=False),
                         nthreads=jobs)
    dist = setup(name='ai-cad-core', packages=[], ext_modules=compiled,
                 script_args=['build_ext', '--build-lib', 'lib', '-j', str(jobs)])
    builder = dist.get_command_obj('build_ext')
    paths = {name: str(Path(builder.get_ext_fullpath(name)).resolve(strict=True)) for name in modules}
    Path('extensions.json').write_text(json.dumps(paths), encoding='utf-8')


if __name__ == '__main__':
    build()
