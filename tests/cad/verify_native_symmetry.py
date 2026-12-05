"""验证对称面→距离参考→关联原点/轴系；合成坐标不是方向盘尺寸。"""
import json
import math
from datetime import datetime
from pathlib import Path

from ai_cad import cad_session
from ai_cad.steering_wheel import native_symmetry, native_datum, runtime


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
                      'ColumnStart': (0, 0, -10), 'ColumnEnd': (0, 0, 10),
                      'OriginSeed': (0, -10, 10)}.items():
        point = factory.AddNewPointCoord(*xyz)
        point.Name = name
        support.AppendHybridShape(point)
    column = factory.AddNewLinePtPt(part.CreateReferenceFromObject(support.HybridShapes.Item('ColumnStart')),
                                   part.CreateReferenceFromObject(support.HybridShapes.Item('ColumnEnd')))
    column.Name = 'Column'
    support.AppendHybridShape(column)
    bottom = factory.AddNewPlaneOffset(part.OriginElements.PlaneXY, -5.0, False)
    bottom.Name = 'BottomSurface'
    support.AppendHybridShape(bottom)
    fixture_axis = part.AxisSystems.Add()
    fixture_axis.Name = 'FixtureSphereAxis'
    sphere = factory.AddNewSphere(part.CreateReferenceFromObject(support.HybridShapes.Item('OriginSeed')),
        part.CreateReferenceFromObject(fixture_axis), 2.0, -90.0, 90.0, 0.0, 360.0)
    sphere.Limitation = 1
    sphere.Name = 'DistanceSurface'
    support.AppendHybridShape(sphere)
    part.Update()
    source = folder / 'Input.CATPart'
    doc.SaveAs(str(source))
    original_hash = runtime.digest(source)
    names = ['Left1', 'Right1', 'Left2', 'Right2', 'Column']
    objects = {name: [{'collection': 'HybridBodies', 'name': 'Inputs'},
                      {'collection': 'HybridShapes', 'name': name}] for name in names}
    datum_parameters = {'symmetry_path': [{'collection': 'HybridBodies', 'name': native_symmetry.CONTAINER},
                                         {'collection': 'HybridShapes', 'name': 'SymmetryPlane'}],
        'column_path': objects['Column'],
        'seed_path': [{'collection': 'HybridBodies', 'name': 'B10_ReferenceDistance'},
                      {'collection': 'HybridShapes', 'name': 'ClosestSurfacePoint'}],
        'bottom_path': [{'collection': 'HybridBodies', 'name': 'Inputs'}, {'collection': 'HybridShapes', 'name': 'BottomSurface'}],
        'line_limits_mm': [-50, 50], 'allow_non_coplanar': False, 'positive_y': [0, 1, 0], 'positive_z': [0, 0, 1]}
    distance_parameters = {'plane_path': datum_parameters['symmetry_path'],
        'surface_path': [{'collection': 'HybridBodies', 'name': 'Inputs'}, {'collection': 'HybridShapes', 'name': 'DistanceSurface'}],
        'offset_mm': 30.0, 'reverse_offset': False, 'extremum_type': 0}
    definition = {'fixture_only': True, 'parameters': {}, 'max_attempts': 1,
                  'external_objects': {'source': {'path': str(source), 'sha256': original_hash,
                      'unit': 'mm', 'coordinate_system': 'design_global', 'objects': objects}},
                  'steps': [{'id': 'symmetry', 'operation': 'native_symmetry', 'inputs': {'source': 'source'},
                      'parameters': {'point_pairs': [['Left1', 'Right1'], ['Left2', 'Right2']],
                                     'column_binding': 'Column', 'positive_normal': [0, 1, 0]},
                      'output': 'symmetry_part', 'check': {'measurement': 'up_to_date', 'minimum': 1,
                                                         'source': 'technical feature update; not DS'}},
                      {'id': 'reference_distance', 'operation': 'native_reference_distance', 'inputs': {'source': 'symmetry_part'},
                       'parameters': distance_parameters, 'output': 'distance_part',
                       'check': {'measurement': 'up_to_date', 'minimum': 1, 'source': 'technical distance reference; not DS'}},
                      {'id': 'origin', 'operation': 'native_datum', 'inputs': {'source': 'distance_part'},
                       'parameters': datum_parameters, 'output': 'basis_part',
                       'check': {'measurement': 'up_to_date', 'minimum': 1, 'source': 'technical axis update; not DS'}}]}
    # 通过正式执行边界创建，锚文档只绑定会话，实际建模作用于运行副本。
    with cad_session.session(cad_session.bound_connector({'pid': pids[0], 'document': str(source)})):
        run, state = runtime.start(definition, {}, folder)
    assert state['status'] == 'completed', state.get('error')
    result_path = run / state['outputs']['basis_part']['file']
    output = app.Documents.Open(str(result_path))
    initial = native_symmetry.measure(output, [0, 1, 0])
    initial_datum = native_datum.measure(output, datum_parameters)
    assert math.dist(initial_datum['origin_mm'], [0, 0, -5]) < 1e-6
    initial_distance = native_datum.measure_reference_distance(output, distance_parameters)
    assert abs(initial_distance['minimum_distance_mm'] - 38) < 1e-5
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
    source_shapes.Item('BottomSurface').Offset.Value = -8
    output.Part.Update()
    translated_datum = native_datum.measure(output, datum_parameters)
    assert math.dist(translated_datum['origin_mm'], [0, 5, -8]) < 1e-6
    # 同时验证方向关联：绕Y旋转输入点，底面仍为z=-8，不重建轴系。
    sine, cosine = math.sin(math.pi / 6), math.cos(math.pi / 6)
    for name in ['Left1', 'Right1', 'Left2', 'Right2', 'ColumnStart', 'ColumnEnd', 'OriginSeed']:
        point = source_shapes.Item(name)
        x, z = point.X.Value, point.Z.Value
        point.X.Value, point.Z.Value = cosine*x+sine*z, -sine*x+cosine*z
    output.Part.Update()
    rotated_datum = native_datum.measure(output, datum_parameters)
    assert math.dist(rotated_datum['z'], [sine, 0, cosine]) < 1e-8
    assert math.dist(rotated_datum['origin_mm'], [-8 * math.tan(math.pi/6), 5, -8]) < 1e-6
    assert output.Part.AxisSystems.Count == 2  # 一个球面夹具轴系、一个生产关联轴系。
    distance_shapes = output.Part.HybridBodies.Item('B10_ReferenceDistance').HybridShapes
    distance_shapes.Item('ReferenceOffset').OffsetValue.Value = 40.0
    output.Part.Update()
    updated_distance = native_datum.measure_reference_distance(output, distance_parameters)
    assert abs(updated_distance['minimum_distance_mm'] - 53) < 1e-5
    # 不污染运行输出哈希：另存专用关联更新样件，原执行证据保持只读。
    updated_path = folder / 'Updated.CATPart'
    output.SaveAs(str(updated_path))
    output.Close()
    output = app.Documents.Open(str(updated_path))
    reopened = native_symmetry.measure(output, [0, 1, 0])
    reopened_datum = native_datum.measure(output, datum_parameters)
    reopened_distance = native_datum.measure_reference_distance(output, distance_parameters)
    assert abs(reopened_distance['minimum_distance_mm'] - updated_distance['minimum_distance_mm']) < 1e-5
    assert math.dist(reopened_datum['origin_mm'], rotated_datum['origin_mm']) < 1e-6
    assert math.dist(reopened_datum['z'], rotated_datum['z']) < 1e-8
    assert math.dist(reopened['point_mm'], updated['point_mm']) < 1e-6
    assert counts == [output.Part.HybridBodies.Count,
                      output.Part.HybridBodies.Item(native_symmetry.CONTAINER).HybridShapes.Count]
    assert runtime.digest(source) == original_hash
    assert runtime.digest(result_path) == state['outputs']['basis_part']['sha256']
    output.Activate()
    app.ActiveWindow.ActiveViewer.Reframe()
    report = {'passed': True, 'fixture_only': True, 'ds_status': 'not_evaluated',
              'steps': ['0021', '0022', '0023', '0024', '0025', '0026', '0027', '0029', '0030', '0031', '0032', '0033', '0034'],
              'run': str(run), 'initial': initial, 'updated': updated, 'reopened': reopened,
              'source_unchanged': True, 'feature_counts_unchanged': counts,
              'initial_datum': initial_datum, 'translated_datum': translated_datum,
              'rotated_datum': rotated_datum, 'reopened_datum': reopened_datum,
              'initial_distance': initial_distance, 'updated_distance': updated_distance, 'reopened_distance': reopened_distance,
              'updated_part': str(updated_path), 'updated_sha256': runtime.digest(updated_path)}
    (folder / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
