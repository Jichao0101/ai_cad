"""重开已完成HTTP任务的轮圈引导产物，读回本运行基准和引导几何；保留模型可见。"""
import argparse
import hashlib
import json
import math
from pathlib import Path

from ai_cad import cad_session
from ai_cad.steering_wheel import flow, native_symmetry, native_datum, rim_guides


def compare_numbers(actual, expected):
    """比较保存前后的数值；显示引用文字不作为对象身份判据。"""
    if isinstance(expected, dict):
        for key, value in expected.items():
            compare_numbers(actual[key], value)
    elif isinstance(expected, list):
        assert len(actual) == len(expected)
        for left, right in zip(actual, expected):
            compare_numbers(left, right)
    elif isinstance(expected, (int, float)):
        assert math.isfinite(actual) and abs(actual-expected) <= 1e-6, (actual, expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task-directory', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    task = json.loads((args.task_directory/'task.json').read_text(encoding='utf-8'))
    states = list(Path(task['runtime_root']).glob('*/state.json'))
    assert len(states) == 1
    state = json.loads(states[0].read_text(encoding='utf-8'))
    assert task['workflow'] == 'reference_rim_guides' and state['status'] == 'completed'
    folder = states[0].parent
    for record in state['outputs'].values():
        assert hashlib.sha256((folder/record['file']).read_bytes()).hexdigest() == record['sha256']
    output = state['outputs']['rim_guides_part']
    path = (folder/output['file']).resolve()
    app = cad_session.bound_connector(task['binding'])()
    # 展示端可能已打开产物；先关闭该已保存文档，再从磁盘重开，不关闭其他文档。
    for index in range(app.Documents.Count, 0, -1):
        opened = app.Documents.Item(index)
        if Path(opened.FullName).resolve() == path:
            assert opened.Saved, 'Presentation document has unsaved changes'
            opened.Close()
    doc = app.Documents.Open(str(path))
    assert Path(doc.FullName).resolve() == path
    parameters = {step['id']: flow.resolve(step['parameters'], state['parameters']) for step in state['flow']['steps']}
    measured = {
        'symmetry_part': native_symmetry.measure(doc, parameters['symmetry']['positive_normal']),
        'distance_part': native_datum.measure_reference_distance(doc, parameters['reference_distance']),
        'basis_part': native_datum.measure(doc, parameters['origin']),
        'rim_guides_part': rim_guides.measure(doc, parameters['rim_guides']),
    }
    for name, values in measured.items():
        compare_numbers(values, state['outputs'][name]['measurements'])
        assert values['up_to_date'] == 1
    part = doc.Part
    structure = {'input_count': part.HybridBodies.Item('B00_DesignInputs').HybridShapes.Count,
                 'guide_feature_count': part.HybridBodies.Item(rim_guides.CONTAINER).HybridShapes.Count,
                 'hybrid_bodies': part.HybridBodies.Count, 'axis_systems': part.AxisSystems.Count,
                 'main_body_shapes': part.MainBody.Shapes.Count}
    assert structure == {'input_count': 6, 'guide_feature_count': 12, 'hybrid_bodies': 5,
                         'axis_systems': 1, 'main_body_shapes': 0}, structure
    assert hashlib.sha256(path.read_bytes()).hexdigest() == output['sha256']
    doc.Activate()
    app.ActiveWindow.ActiveViewer.Reframe()
    report = {'task_id': args.task_directory.name, 'run_id': state['run_id'], 'revision': state['revision'],
              'parameters': state['parameters'], 'file': str(path), 'sha256': output['sha256'],
              'structure': structure, 'measurements': measured, 'save_reopen_passed': True,
              'ds_status': 'not_evaluated'}
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'report': str(args.report), 'revision': state['revision'], 'save_reopen_passed': True}))


if __name__ == '__main__':
    from ai_cad.server import _service_instance
    # 重开/显示也会修改宿主文档生命周期，必须与插件服务互斥。
    with _service_instance():
        main()
