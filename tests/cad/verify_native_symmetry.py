"""验证知识树0021–0026的原生关联链；合成坐标仅为技术夹具，不是方向盘尺寸。"""
import json
import math
from datetime import datetime
from pathlib import Path

from ai_cad import cad_session
from ai_cad.steering_wheel import native_symmetry, runtime


def main():
    import win32com.client
    root = Path(__file__).resolve().parents[2]
    folder = root / 'runs' / datetime.now().strftime('native-symmetry-%Y%m%d-%H%M%S')
    folder.mkdir(parents=True)
    app = win32com.client.GetActiveObject('CATIA.Application')
    pids = cad_session.application_processes(app.FullName)
    if len(pids) != 1:
        raise ValueError('Exactly one CATIA host required')
    doc = app.Documents.Add('Part')
    part = doc.Part
    support = part.HybridBodies.Add()
    support.Name = 'Inputs'
    factory = part.HybridShapeFactory
    for name, xyz in {'Left1': (0, -10, 0), 'Right1': (0, 10, 0),
                      'Left2': (20, -10, 0), 'Right2': (20, 10, 0),
                      'ColumnStart': (0, 0, -10), 'ColumnEnd': (0, 0, 10)}.items():
        point = factory.AddNewPointCoord(*xyz)
        point.Name = name
        support.AppendHybridShape(point)
    column = factory.AddNewLinePtPt(part.CreateReferenceFromObject(support.HybridShapes.Item('ColumnStart')),
                                   part.CreateReferenceFromObject(support.HybridShapes.Item('ColumnEnd')))
    column.Name = 'Column'
    support.AppendHybridShape(column)
    part.Update()
    source = folder / 'Input.CATPart'
    doc.SaveAs(str(source))
    original_hash = runtime.digest(source)
    names = ['Left1', 'Right1', 'Left2', 'Right2', 'Column']
    objects = {name: [{'collection': 'HybridBodies', 'name': 'Inputs'},
                      {'collection': 'HybridShapes', 'name': name}] for name in names}
    definition = {'fixture_only': True, 'parameters': {}, 'max_attempts': 1,
                  'external_objects': {'source': {'path': str(source), 'sha256': original_hash,
                      'unit': 'mm', 'coordinate_system': 'design_global', 'objects': objects}},
                  'steps': [{'id': 'symmetry', 'operation': 'native_symmetry', 'inputs': {'source': 'source'},
                      'parameters': {'point_pairs': [['Left1', 'Right1'], ['Left2', 'Right2']],
                                     'column_binding': 'Column', 'positive_normal': [0, 1, 0]},
                      'output': 'symmetry_part', 'check': {'measurement': 'up_to_date', 'minimum': 1,
                                                         'source': 'technical feature update; not DS'}}]}
    # 通过正式执行边界创建，锚文档只绑定会话，实际建模作用于运行副本。
    with cad_session.session(cad_session.bound_connector({'pid': pids[0], 'document': str(source)})):
        run, state = runtime.start(definition, {}, folder)
    assert state['status'] == 'completed', state.get('error')
    result_path = run / state['outputs']['symmetry_part']['file']
    output = app.Documents.Open(str(result_path))
    initial = native_symmetry.measure(output, [0, 1, 0])
    assert math.dist(initial['point_mm'], [0, 0, 0]) < 1e-6
    assert initial['plane_parents'] == ['MidpointLine', 'Column']
    counts = [output.Part.HybridBodies.Count,
              output.Part.HybridBodies.Item(native_symmetry.CONTAINER).HybridShapes.Count]
    assert counts[1] == 6
    # 保存后的副本改源点，绝不重建对称面，也不修改外部原件。
    source_shapes = output.Part.HybridBodies.Item('Inputs').HybridShapes
    for name in ['Left1', 'Right1', 'Left2', 'Right2', 'ColumnStart', 'ColumnEnd']:
        point = source_shapes.Item(name)
        point.Y.Value = point.Y.Value + 5
    output.Part.Update()
    updated = native_symmetry.measure(output, [0, 1, 0])
    assert math.dist(updated['point_mm'], [0, 5, 0]) < 1e-6
    assert math.dist(updated['normal'], [0, 1, 0]) < 1e-8
    # 不污染运行输出哈希：另存专用关联更新样件，原执行证据保持只读。
    updated_path = folder / 'Updated.CATPart'
    output.SaveAs(str(updated_path))
    output.Close()
    output = app.Documents.Open(str(updated_path))
    reopened = native_symmetry.measure(output, [0, 1, 0])
    assert math.dist(reopened['point_mm'], updated['point_mm']) < 1e-6
    assert counts == [output.Part.HybridBodies.Count,
                      output.Part.HybridBodies.Item(native_symmetry.CONTAINER).HybridShapes.Count]
    assert runtime.digest(source) == original_hash
    assert runtime.digest(result_path) == state['outputs']['symmetry_part']['sha256']
    output.Activate()
    app.ActiveWindow.ActiveViewer.Reframe()
    report = {'passed': True, 'fixture_only': True, 'ds_status': 'not_evaluated',
              'steps': ['0021', '0022', '0023', '0024', '0025', '0026'],
              'run': str(run), 'initial': initial, 'updated': updated, 'reopened': reopened,
              'source_unchanged': True, 'feature_counts_unchanged': counts,
              'updated_part': str(updated_path), 'updated_sha256': runtime.digest(updated_path)}
    (folder / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
