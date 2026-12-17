"""源码使用包资源，冻结版仅从本次编译的资源模块读取。"""
import json
import sys
from importlib.resources import files
from pathlib import Path

SKILL_ID = 'builtin:steering-wheel-design'


def embedded(name):
    from . import _assets
    return _assets.read(name)


def data(package, name):
    if getattr(sys, 'frozen', False):
        return json.loads(embedded(package.replace('.', '/') + '/' + name))
    return json.loads(files(package).joinpath(name).read_text(encoding='utf-8'))


def skill_text(reference, base):
    if getattr(sys, 'frozen', False):
        if reference != SKILL_ID:
            raise ValueError('Frozen service requires the bundled Skill')
        return embedded('skill')
    return (Path(base) / reference).read_text(encoding='utf-8')
