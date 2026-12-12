"""12/6点定位草图及五条关联内部偏置工序；保存与恢复由执行端管理。"""
import math
from pathlib import Path

from ai_cad import native_bridge
from .inputs import resolve_object
from . import cad_frame, section_sources


def validate(parameters):
    clock = parameters.get('clock')
    configuration = 'wrap_layers_mm' if clock == '12' else 'offsets_mm'
    if set(parameters) != {'clock', 'axis_path', configuration} or clock not in ('12','6'):
        raise ValueError('12 oclock requires wrap_layers_mm; 6 oclock requires signed offsets_mm')
    if not isinstance(parameters['axis_path'], list) or not parameters['axis_path']:
        raise ValueError('Explicit section axis path required')
    if clock == '12':
        layers = parameters['wrap_layers_mm']
        if (not isinstance(layers, dict) or set(layers) != {'leather', 'mat', 'foam'}
                or any(type(v) not in (int,float) or not math.isfinite(v) or v < 0 for v in layers.values())):
            raise ValueError('Wrap layers require three nonnegative finite thicknesses in mm')
        total = sum(layers.values())
        if not math.isfinite(total) or total <= 0:
            raise ValueError('Wrap total must be positive finite mm')
        # 知识树H42/W42的样件方向，不推定任意输入的向内法向；6点冲突独立保留。
        return [-total, -total, -total, -total, total]
    values = parameters['offsets_mm']
    if (not isinstance(values, list) or len(values) != 5
            or any(type(v) not in (int,float) or not math.isfinite(v) or v == 0 for v in values)):
        raise ValueError('Exactly five finite nonzero signed offsets required')
    return values


def create(document, parameters, report_dir, expected_curves):
    signed_offsets = validate(parameters)
    part = document.Part
    clock = parameters['clock']
    axis = resolve_object(part, parameters['axis_path'])
    sources, actual = _sources(document, clock, expected_curves)
    name = 'B30_Section'+clock
    if any(part.HybridBodies.Item(i).Name == name for i in range(1,part.HybridBodies.Count+1)):
        raise ValueError('Section container already exists; do not replay')
    container = part.HybridBodies.Add()
    container.Name = name
    sketch = container.HybridSketches.Add(part.CreateReferenceFromObject(part.OriginElements.PlaneXY))
    sketch.Name = 'Section'+clock+'Offsets'
    for index,(source,value) in enumerate(zip(sources,signed_offsets),1):
        rows = native_bridge.create_internal_section_offset(document,Path(report_dir)/str(index),
            sketch=sketch.Name,source=source.Name,axis=axis.Name,offset_mm=value)
    part.UpdateObject(sketch)
    return _measure(document, sketch, rows, parameters, actual)


def _sources(document, clock, expected_curves):
    """同名提取曲线可能已反向，构造和重开均按当前运行的有向样本核对。"""
    part = document.Part
    sources = [resolve_object(part, [{'collection':'HybridBodies','name':'B30_SectionSources'},
                                    {'collection':'HybridShapes','name':f'Section{clock}Source{i}'}]) for i in range(1,6)]
    expected = {f'Section{clock}Source{i}':expected_curves[f'Section{clock}Source{i}'] for i in range(1,6)}
    actual = section_sources.measure_curves(document, dict(zip(expected, sources, strict=True)))
    section_sources.verify_directed_curves(expected, actual)
    return sources, actual


def _ordered_offsets(rows, clock, signed_offsets):
    """原生报告包含其他草图，按投影引用恢复五条曲线的角色顺序。"""
    offsets = [row for row in rows if row['record'] == 'offset'
               and row['sketch']['alias'] == 'Section'+clock+'Offsets']
    if len(offsets) != 5 or len({r['geometry']['alias'] for r in offsets}) != 5:
        raise ValueError('Internal section requires five distinct offsets')
    ordered = []
    for index, value in enumerate(signed_offsets, 1):
        projection = f'Section{clock}Source{index}_Projection'
        matches = [r for r in offsets if r['reference']['alias'] == projection]
        if len(matches) != 1:
            raise ValueError('偏置投影引用缺失或重复：'+projection)
        row = matches[0]
        internal = row.get('internal_value')
        if (row['geometry'].get('type') != '2DOffsetCurve' or 'external_operation_mode' in row
                or row.get('corner_type') != 1 or type(internal) not in (float, int)
                or not math.isfinite(internal) or abs(internal-value/1000) > 1e-12):
            raise ValueError('偏置类型、方向或数值不符：'+projection)
        ordered.append(row)
    return ordered


def _measure(document, sketch, rows, parameters, actual):
    part = document.Part
    clock = parameters['clock']
    signed_offsets = validate(parameters)
    offsets = _ordered_offsets(rows, clock, signed_offsets)
    spa = document.GetWorkbench('SPAWorkbench')
    curves = []
    for index, (row, value) in enumerate(zip(offsets, signed_offsets, strict=True), 1):
        alias = row['geometry']['alias']
        curve = sketch.GeometricElements.Item(alias)
        length = float(spa.GetMeasurable(part.CreateReferenceFromObject(curve)).Length)
        if not math.isfinite(length) or length <= 0:
            raise ValueError('Invalid internal offset curve length')
        curves.append({'source':f'Section{clock}Source{index}', 'geometry':alias, 'offset_mm':value,
                       'readback_offset_mm':row['internal_value']*1000,'length_mm':length})
    if not part.IsUpToDate(sketch):
        raise ValueError('Internal section is not up to date')
    result = {'source_readback':actual, 'curves':curves,'offset_count':5,'frame':cad_frame.read(sketch),'up_to_date':1}
    if clock == '12':
        result['q04_measurement'] = measure_distances(document, sketch, offsets)
        result['q04_measurement']['signed_offsets_mm'] = [row['readback_offset_mm'] for row in curves]
        result['q04_measurement']['configuration'] = {
            'layers_mm': dict(parameters['wrap_layers_mm']), 'total_mm': signed_offsets[-1],
            'signed_offsets_mm': signed_offsets, 'source_cells': 'H42,V42,W42',
            'business_applicability': 'not_confirmed'}
    return result


def read_reopened(document, parameters, report_dir, expected_curves, before):
    """只读已保存件。构造不一致时停止，避免向轮廓工序传递未验证的偏置。"""
    clock = parameters['clock']
    sketch = resolve_object(document.Part, [
        {'collection':'HybridBodies', 'name':'B30_Section'+clock},
        {'collection':'HybridSketches', 'name':'Section'+clock+'Offsets'}])
    _, actual = _sources(document, clock, expected_curves)
    rows = native_bridge.read_offsets(document, report_dir)
    after = _measure(document, sketch, rows, parameters, actual)
    if (len(after['frame']) != 9 or len(before['frame']) != 9
            or any(not math.isfinite(a-b) or abs(a-b)>1e-7
                   for a,b in zip(before['frame'], after['frame']))):
        raise ValueError('重开后偏置草图轴系不一致')
    for old, new in zip(before['curves'], after['curves'], strict=True):
        if (old['source'] != new['source'] or old['geometry'] != new['geometry']
                or abs(old['length_mm']-new['length_mm']) > section_sources.TOLERANCE):
            raise ValueError('重开后偏置引用或长度不一致：'+new['source'])
    after['reopened_verified'] = True
    return after


def measure_distances(document, sketch, offsets):
    """实测投影到偏置曲线的最小距离，不推定向内方向或最终截面包覆厚度。"""
    part = document.Part
    spa = document.GetWorkbench('SPAWorkbench')
    records = []
    for row in offsets:
        record = {'projection': row['reference']['alias'], 'offset': row['geometry']['alias']}
        try:
            references = [part.CreateReferenceFromObject(sketch.GeometricElements.Item(record[key]))
                          for key in ('projection', 'offset')]
            distance = spa.GetMeasurable(references[0]).GetMinimumDistance(references[1])
            if type(distance) not in (int, float) or not math.isfinite(distance) or distance < 0:
                raise ValueError('Invalid projected-to-offset minimum distance')
            record.update(status='measured', minimum_distance_mm=distance)
        except Exception as error:
            record.update(status='not_executed', reason=type(error).__name__+': '+str(error))
        records.append(record)
    return {'status': 'measured' if len(records) == 5 and all(r['status']=='measured' for r in records)
            else 'not_executed', 'curves': records,
            'scope': 'projected-to-offset minimum distances; not inward direction, constant-distance proof or final profile clearance'}
