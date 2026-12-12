"""B00隔离设计输入：仅导入显式绑定的点/线/面，不继承阶段成品及构造历史。

源文档和新目标文档由CAD执行端持有。输入几何冻结为无外链结果；来源版本由
执行器的输入哈希管理，后续建模保留目标文档内部的原生引用。
"""
import math

from .inputs import resolve_object, InputSelectionError


CONTAINER = 'B00_DesignInputs'


def _measure(doc, feature):
    """导入前后读取尺寸和位置；用于检测坐标/尺度错配，不宣称全拓扑等价。"""
    import pythoncom
    import win32com.client
    measured = doc.GetWorkbench('SPAWorkbench').GetMeasurable(doc.Part.CreateReferenceFromObject(feature))
    kind = int(measured.GeometryName)
    if kind == 11:  # 本机官方CATIAMeasurable.idl: CatMeasurablePoint。
        family, method, count, size = 'point', 'GetPoint', 3, None
    elif kind in (8, 9, 10):
        family, method, count, size = 'curve', 'GetPointsOnCurve', 9, float(measured.Length)
    elif kind in (3, 4, 5, 6, 7):
        family, method, count, size = 'surface', 'GetCOG', 3, float(measured.Area)
    else:
        raise ValueError('Design input must be a point, curve or surface; not a solid/body or axis')
    values = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT,
                                    [0.0] * count)
    measured._oleobj_.Invoke(measured._oleobj_.GetIDsOfNames(method), 0, 1, 0, values)
    positions = list(values.value)
    if not all(math.isfinite(v) for v in positions) or (size is not None and (not math.isfinite(size) or size <= 0)):
        raise ValueError('Design input has non-finite or empty geometry')
    return {'family': family, 'positions_mm': positions, 'size': size,
            'size_unit': 'm2' if family == 'surface' else 'mm' if family == 'curve' else None}


def _compare(before, after):
    if before['family'] != after['family']:
        raise ValueError('Input geometry family changed during import')
    a, b = before['positions_mm'], after['positions_mm']
    if len(a) != len(b):
        raise ValueError('Input measurement dimensions changed during import')
    # 曲线的参数方向允许反向，端点和中点仍必须保持同一空间位置。
    error = max(math.dist(a[i:i+3], b[i:i+3]) for i in range(0, len(a), 3))
    if before['family'] == 'curve':
        reverse = b[6:9] + b[3:6] + b[0:3]
        error = min(error, max(math.dist(a[i:i+3], reverse[i:i+3]) for i in (0, 3, 6)))
    if error > 1e-6:
        raise ValueError('Input position changed during import')
    if before['size'] is not None:
        tolerance = 1e-12 if before['family'] == 'surface' else 1e-6
        if not math.isclose(before['size'], after['size'], rel_tol=1e-8, abs_tol=tolerance):
            raise ValueError('Input size changed during import')
    return error


def measure_role(source, feature, name, expected):
    """选区预检和正式导入共用几何类型、有效尺寸和位置检查。"""
    labels = {'point': '点', 'curve': '曲线', 'surface': '曲面'}
    try:
        measured = _measure(source, feature)
    except ValueError as error:
        raise InputSelectionError(name, '输入角色“'+name+'”的几何不可用：'+str(error)) from error
    if measured['family'] != expected:
        raise InputSelectionError(name, '输入角色“'+name+'”需要'+labels[expected]+
                                  '，实际选择了'+labels[measured['family']]+'，请重新选择对象。')
    return measured


def _column_direction(document, feature):
    from .native_symmetry import column_direction
    reference = document.Part.CreateReferenceFromObject(feature)
    measurable = document.GetWorkbench('SPAWorkbench').GetMeasurable(reference)
    try:
        return column_direction(measurable)
    except Exception as error:
        raise ValueError('无法读取管柱直线方向，请核对管柱轴线。') from error


def check_symmetry_inputs(spec, geometry_by_role):
    """使用登记流程的配对和正向，在预览和执行入口核对跨文件基准。"""
    from . import native_symmetry, symmetry_points
    positions = {k:v['positions_mm'] for k,v in geometry_by_role.items() if v['family'] in ('point','curve')}
    direction = geometry_by_role[spec['column_binding']]['direction']
    pairs = [[positions[name] for name in pair] for pair in spec['point_pairs']]
    try:
        geometry = symmetry_points.solve(pairs, spec['positive_normal'])
    except ValueError as error:
        raise ValueError('请核对四个特征点的配对和设计坐标方向。' + str(error)) from error
    try:
        native_symmetry.check_column_geometry(positions[spec['column_binding']], direction, geometry)
    except ValueError as error:
        raise ValueError('管柱轴线与对称基准不一致，请核对文件坐标和管柱选择。' + str(error)) from error


def inspect_role(document, feature, name, family, symmetry):
    measured = measure_role(document, feature, name, family)
    if symmetry and name == symmetry['column_binding']:
        try:
            measured['direction'] = _column_direction(document, feature)
        except ValueError as error:
            raise InputSelectionError(name, str(error)) from error
    return measured


def symmetry_spec(definition):
    steps = definition['steps']
    if [s['operation'] for s in steps[:2]] == ['design_inputs', 'native_symmetry']:
        return {k:steps[1]['parameters'][k] for k in ('point_pairs','column_binding','positive_normal')}


def create(sources, target, objects, expected_families):
    """只接受空Part；所有源对象唯一定位并检查类型后，才开始导入。"""
    if not isinstance(objects, dict) or not objects or any(not isinstance(k, str) or not k.strip() for k in objects):
        raise ValueError('Explicit named input bindings required')
    if (not isinstance(expected_families, dict) or set(expected_families) != set(objects)
            or any(value not in ('point', 'curve', 'surface') for value in expected_families.values())):
        raise ValueError('Every input binding requires an explicit point/curve/surface family')
    if not isinstance(sources, dict) or not sources:
        raise ValueError('Named source documents required')
    for binding in objects.values():
        if (not isinstance(binding, dict) or set(binding) != {'source', 'object_path'}
                or not isinstance(binding['source'], str) or binding['source'] not in sources):
            raise ValueError('Each role requires an explicit source and object path')
    if {binding['source'] for binding in objects.values()} != set(sources):
        raise ValueError('Unused source document')
    if any(source.FullName == target.FullName for source in sources.values()):
        raise ValueError('Source and target must be different documents')
    part = target.Part
    body_hybrids = part.MainBody.HybridBodies
    if (part.HybridBodies.Count or part.AxisSystems.Count or part.Bodies.Count != 1
            or part.MainBody.Shapes.Count or part.MainBody.Sketches.Count
            or (body_hybrids is not None and body_hybrids.Count)):
        raise ValueError('Design inputs require an empty target Part')
    features = {name: resolve_object(sources[binding['source']].Part, binding['object_path'])
                for name, binding in objects.items()}
    before = {}
    for name, feature in features.items():
        before[name] = measure_role(sources[objects[name]['source']], feature, name, expected_families[name])
    container = part.HybridBodies.Add()
    container.Name = CONTAINER
    bindings, measurements = {}, {}
    for name, feature in features.items():
        source = sources[objects[name]['source']]
        source.Activate()
        selected = source.Selection
        selected.Clear()
        selected.Add(feature)
        try:
            selected.Copy()
        finally:
            selected.Clear()
        target.Activate()
        part.InWorkObject = container
        count = container.HybridShapes.Count
        selected = target.Selection
        selected.Clear()
        selected.Add(container)
        try:
            selected.PasteSpecial('CATPrtResultWithOutLink')
        finally:
            selected.Clear()
        part.Update()
        imported_count = container.HybridShapes.Count
        set_count, body_count = part.HybridBodies.Count, part.Bodies.Count
        if imported_count != count + 1 or set_count != 1 or body_count != 1:
            raise ValueError(
                f'Import must produce exactly one isolated geometric result: input={name!r}, '
                f'features_before={count}, features_after={imported_count}, '
                f'geometrical_sets={set_count}, bodies={body_count}')
        imported = container.HybridShapes.Item(count + 1)
        imported.Name = name
        after = _measure(target, imported)
        error = _compare(before[name], after)
        measurements[name] = {'expected_family': expected_families[name],
                              'before': before[name], 'after': after, 'position_error_mm': error}
        bindings[name] = [{'collection': 'HybridBodies', 'name': CONTAINER},
                          {'collection': 'HybridShapes', 'name': name}]
    return {'imported_count': len(bindings), 'objects': bindings, 'geometry': measurements,
            'up_to_date': int(part.IsUpToDate(container)),
            'scope': 'frozen supplied design inputs only; source history and finished stages excluded'}
