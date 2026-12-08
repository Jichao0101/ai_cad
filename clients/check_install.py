"""离线启动自检：核验执行文件及固定资源，不连接或修改CATIA。"""
import json
import sys
from importlib.resources import files


def main():
    import pythoncom
    import win32com.client
    import tkinter
    from ai_cad.steering_wheel.runtime import execution_signature
    names = ['section9_profile.json', 'section_pair_profiles.json',
             'section_sources.json', 'reference_rim_bridges.json']
    for name in names:
        json.loads(files('ai_cad.steering_wheel').joinpath(name).read_text(encoding='utf-8'))
    json.loads(files('ai_cad').joinpath('capabilities.json').read_text(encoding='utf-8'))
    print(json.dumps({'frozen': bool(getattr(sys, 'frozen', False)),
                      'execution_signature': execution_signature(),
                      'resources_checked': len(names) + 1,
                      'cad_connected': False}, ensure_ascii=False))


if __name__ == '__main__':
    main()
