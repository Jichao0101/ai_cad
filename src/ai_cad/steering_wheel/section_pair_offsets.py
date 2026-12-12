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
    sources = [resolve_object(part, [{'collection':'HybridBodies','name':'B30_SectionSources'},
                                    {'collection':'HybridShapes','name':f'Section{clock}Source{i}'}]) for i in range(1,6)]
    # 同名对象在另存并经过上游工序后仍可能反向。必须在首次创建草图之前核对。
    expected = {f'Section{clock}Source{i}':expected_curves[f'Section{clock}Source{i}'] for i in range(1,6)}
    actual = section_sources.measure_curves(document, dict(zip(expected, sources, strict=True)))
    section_sources.verify_directed_curves(expected, actual)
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
    offsets = [r for r in rows if r.get('record') == 'offset' and r['sketch']['alias'] == sketch.Name]
    if len(offsets) != 5:
        raise ValueError('Internal section did not produce exactly five offsets')
    spa = document.GetWorkbench('SPAWorkbench')
    curves = []
    for source,value in zip(sources,signed_offsets):
        matching = [r for r in offsets if r['reference']['alias'] == source.Name+'_Projection']
        if (len(matching) != 1 or not math.isfinite(matching[0]['internal_value'])
                or abs(matching[0]['internal_value']-value/1000) > 1e-12):
            raise ValueError('Internal offset reference or value changed during construction')
        curve = sketch.GeometricElements.Item(matching[0]['geometry']['alias'])
        length = float(spa.GetMeasurable(part.CreateReferenceFromObject(curve)).Length)
        if not math.isfinite(length) or length <= 0:
            raise ValueError('Invalid internal offset curve length')
        curves.append({'source':source.Name,'offset_mm':value,
                       'readback_offset_mm':matching[0]['internal_value']*1000,'length_mm':length})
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
