# -*- mode: python ; coding: utf-8 -*-
import json
from pathlib import Path

config = json.loads((Path(SPECPATH) / 'freeze.json').read_text(encoding='utf-8'))
root = Path(config['root'])
extensions = config['extensions']
# 先从源码分析全部导入（包括函数内导入），仅在生成 PYZ 时排除已编译模块。
a = Analysis([str(root/'packaging/entrypoint.py')],
             pathex=[str(root/'src'), str(root)],
             binaries=[(path, name.rpartition('.')[0].replace('.', '/')) for name, path in extensions.items()],
             excludes=['tools','cadquery','OCP','pyflakes','Cython','setuptools','IPython'],
             hiddenimports=['win32com.client.dynamic','win32crypt','win32process','langgraph.checkpoint.sqlite','aiosqlite', 'win32timezone', 'zlib',
                            *[m for m in extensions if m != 'ai_cad._assets']])
pure = [entry for entry in a.pure if entry[0] not in extensions]
pyz = PYZ(pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='ai-cad', upx=False, console=False)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name='ai-cad')
