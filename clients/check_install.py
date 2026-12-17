"""离线启动自检：核验执行文件及固定资源，不连接或修改CATIA。"""
import json
import sys
from pathlib import Path
from ai_cad import resources


def main():
    import pythoncom
    import win32com.client
    import tkinter
    import os
    if __package__:
        from .plugin_panel import journal_identity
    else:
        from plugin_panel import journal_identity
    # 实际走 pywin32 时间转换，覆盖冻结包中动态导入的 win32timezone。
    journal_identity({'pid': os.getpid()}, {'journal_scope': 'offline-check'})
    from ai_cad.report_files import exports
    reports = exports(dict(run_id='offline', revision=1, ds_status='not_evaluated',
                           results=[dict(id='Q01', name='偏心距', status='not_executed')]), 'state.json', 'checks')
    if not reports['checks.pdf'].startswith(b'%PDF-') or not reports['checks.xlsx'].startswith(b'PK'):
        raise RuntimeError('Engineering report export unavailable')
    from ai_cad.steering_wheel.runtime import execution_signature
    names = ['section9_profile.json', 'section_pair_profiles.json',
             'reference_rim_bridges.json']
    for name in names:
        resources.data('ai_cad.steering_wheel', name)
    resources.data('ai_cad', 'capabilities.json')
    if getattr(sys, 'frozen', False):
        from ai_cad.server import load_workflows
        from ai_cad.steering_wheel import flow
        root = Path(sys.executable).parent
        if 'explain_result' not in resources.skill_text(resources.SKILL_ID, root):
            raise ValueError('Missing Skill contract')
        definitions = load_workflows(root/'config/workflows.json')
        if 'reference_generated_armature' not in definitions:
            raise ValueError('Missing registered design')
        for definition in definitions.values():
            flow.ordered_steps(definition)
    print(json.dumps({'frozen': bool(getattr(sys, 'frozen', False)),
                      'execution_signature': execution_signature(),
                      'resources_checked': len(names) + 1,
                      'report_exports_checked': True, 'panel_identity_checked': True, 'cad_connected': False}, ensure_ascii=False))


if __name__ == '__main__':
    main()
