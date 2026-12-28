"""9点截面的关联求交偏置基础步骤；完整约束截面由后续工序补齐。

工作文档由执行端拥有。这里不打开/关闭文档，不改变检查规则或运行状态。
"""
from ai_cad.operators.cad.construction import ops
import math

from ai_cad.operators.cad import sketch as native_bridge
from .inputs import resolve_object
from . import cad_frame

CONTAINER = 'B30_Section9'
SKETCH = 'Section9Offset'


def validate(parameters):
    if set(parameters) != {'surface_path', 'axis_path', 'offset_mm'}:
        raise ValueError('Section offset requires explicit surface, axis and signed offset')
    for key in ('surface_path', 'axis_path'):
        path = parameters[key]
        if not isinstance(path, list) or not path:
            raise ValueError('Section reference path must be nonempty')
        for segment in path:
            if (not isinstance(segment, dict) or set(segment) != {'collection', 'name'}
                    or segment['collection'] not in {'HybridBodies', 'HybridShapes', 'AxisSystems'}
                    or not isinstance(segment['name'], str) or not segment['name']):
                raise ValueError('Invalid section reference path')
    value = parameters['offset_mm']
    if type(value) not in (int, float) or not math.isfinite(value) or value == 0:
        raise ValueError('Section offset must be a finite nonzero millimetre value')


def create(document, parameters, report_dir):
    """消费本运行的A面和轴系，构造并读回原生关联偏置；不导入原截面。"""
    validate(parameters)
    part = document.Part
    surface = resolve_object(part, parameters['surface_path'])
    axis = resolve_object(part, parameters['axis_path'])
    if any(ops().groups(part).Item(i).Name == CONTAINER for i in range(1, ops().groups(part).Count+1)):
        raise ValueError('Section container already exists; inspect prior result before retrying')
    container = ops().groups(part).Add()
    container.Name = CONTAINER
    # 空草图的临时XY支撑会由原生命令替换为本运行轴系YZ定位引用。
    sketch = container.HybridSketches.Add(ops().references(part)(part.OriginElements.PlaneXY))
    sketch.Name = SKETCH
    native_bridge.create_section_offset(document, report_dir, sketch=SKETCH,
                                        source=surface.Name, axis=axis.Name,
                                        offset_mm=parameters['offset_mm'])
    part.Update()
    return measure(document, parameters['offset_mm'])


def measure(document, expected_offset_mm):
    """读回实际参数及曲线；标记.1是当前中文版原生求交偏置生成的曲线名。"""
    part = document.Part
    sketch = ops().groups(part).Item(CONTAINER).HybridSketches.Item(SKETCH)
    parameters = part.Parameters.SubList(sketch, True)
    values = [parameters.Item(i) for i in range(1, parameters.Count+1)
              if parameters.Item(i).Name.endswith('\\Value')]
    if len(values) != 1 or not math.isfinite(values[0].Value) or abs(values[0].Value-expected_offset_mm) > 1e-9:
        raise ValueError('Section offset parameter readback mismatch')
    curve = sketch.GeometricElements.Item('标记.1')
    length = ops().metrology(document).GetMeasurable(ops().references(part)(curve)).Length
    if not math.isfinite(length) or length <= 0 or not part.IsUpToDate(sketch):
        raise ValueError('Section offset geometry is invalid or out of date')
    return {'offset_mm': values[0].Value, 'curve_length_mm': length,
            'axis_data': cad_frame.read(sketch)}


def read_reopened(document, expected_mm, before):
    after = measure(document, expected_mm)
    a,b = before['axis_data'],after['axis_data']
    if (len(a)!=9 or len(b)!=9 or any(not math.isfinite(x-y) or abs(x-y)>1e-7 for x,y in zip(a,b))
            or not math.isclose(before['curve_length_mm'],after['curve_length_mm'],rel_tol=0,abs_tol=.001)):
        raise ValueError('9 点重开后定位轴系或偏置曲线长度改变')
    return dict(after,reopened_verified=True)
