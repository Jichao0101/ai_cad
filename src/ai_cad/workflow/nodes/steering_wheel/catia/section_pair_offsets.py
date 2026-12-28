"""12/6点定位草图及五条关联内部偏置工序；保存与恢复由执行端管理。"""
from ai_cad.operators.cad.construction import ops
import math
from pathlib import Path

from ai_cad.operators.cad import sketch as native_bridge
from .inputs import resolve_object
from . import cad_frame, section_sources
from .design_parameters import wrap_offsets, wrap_total


def validate(parameters, *, signs=None):
    clock = parameters.get('clock')
    configuration = 'wrap_layers_mm' if clock == '12' else 'offsets_mm'
    if set(parameters) != {'clock', 'axis_path', configuration} or clock not in ('12','6'):
        raise ValueError('12 oclock requires wrap_layers_mm; 6 oclock requires signed offsets_mm')
    if not isinstance(parameters['axis_path'], list) or not parameters['axis_path']:
        raise ValueError('Explicit section axis path required')
    if clock == '12':
        if signs is None:
            return wrap_offsets(parameters['wrap_layers_mm'])
        if len(signs)!=5 or any(type(s) is not int or s not in (-1,1) for s in signs):
            raise ValueError('12 点试算必须给出五个独立方向')
        total = wrap_total(parameters['wrap_layers_mm'])
        return [s*total for s in signs]
    if signs is not None:
        raise ValueError('6 点方向冲突须保留本次显式输入')
    values = parameters['offsets_mm']
    if (not isinstance(values, list) or len(values) != 5
            or any(type(v) not in (int,float) or not math.isfinite(v) or v == 0 for v in values)):
        raise ValueError('Exactly five finite nonzero signed offsets required')
    return values


def create(document, parameters, report_dir, expected_curves, *, signs=None):
    signed_offsets = validate(parameters,signs=signs)
    part = document.Part
    clock = parameters['clock']
    axis = resolve_object(part, parameters['axis_path'])
    sources, actual = _sources(document, clock, expected_curves)
    name = 'B30_Section'+clock
    if any(ops().groups(part).Item(i).Name == name for i in range(1,ops().groups(part).Count+1)):
        raise ValueError('Section container already exists; do not replay')
    container = ops().groups(part).Add()
    container.Name = name
    sketch = container.HybridSketches.Add(ops().references(part)(part.OriginElements.PlaneXY))
    sketch.Name = 'Section'+clock+'Offsets'
    for index,(source,value) in enumerate(zip(sources,signed_offsets),1):
        rows = native_bridge.create_internal_section_offset(document,Path(report_dir)/str(index),
            sketch=sketch.Name,source=source.Name,axis=axis.Name,offset_mm=value)
    part.UpdateObject(sketch)
    return _measure(document, sketch, rows, parameters, actual,signs=signs)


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


def _measure(document, sketch, rows, parameters, actual, *, signs=None):
    part = document.Part
    clock = parameters['clock']
    signed_offsets = validate(parameters,signs=signs)
    offsets = _ordered_offsets(rows, clock, signed_offsets)
    spa = ops().metrology(document)
    curves = []
    for index, (row, value) in enumerate(zip(offsets, signed_offsets, strict=True), 1):
        alias = row['geometry']['alias']
        curve = sketch.GeometricElements.Item(alias)
        length = float(spa.GetMeasurable(ops().references(part)(curve)).Length)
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
            'layers_mm': dict(parameters['wrap_layers_mm']), 'total_mm': abs(signed_offsets[-1]),
            'signed_offsets_mm': signed_offsets, 'source_cells': 'H42,V42,W42' if signs is None else 'V42',
            'business_applicability': 'not_confirmed'}
    return result


def read_reopened(document, parameters, report_dir, expected_curves, before, *, signs=None):
    """只读已保存件。构造不一致时停止，避免向轮廓工序传递未验证的偏置。"""
    clock = parameters['clock']
    sketch = resolve_object(document.Part, [
        {'collection':'HybridBodies', 'name':'B30_Section'+clock},
        {'collection':'HybridSketches', 'name':'Section'+clock+'Offsets'}])
    _, actual = _sources(document, clock, expected_curves)
    rows = native_bridge.read_offsets(document, report_dir)
    after = _measure(document, sketch, rows, parameters, actual,signs=signs)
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
    spa = ops().metrology(document)
    records = []
    for row in offsets:
        record = {'projection': row['reference']['alias'], 'offset': row['geometry']['alias']}
        try:
            references = [ops().references(part)(sketch.GeometricElements.Item(record[key]))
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


def choose_signs(rows, total):
    """只从本次负向试算中选符号，源编号与试算几何须一一对应。"""
    if rows.get('status')!='measured' or len(rows['curves'])!=5:
        raise ValueError('12 点方向试算缺少实测点对')
    signs = []
    for i,row in enumerate(rows['curves'],1):
        if (row['source']!=f'Section12Source{i}' or row.get('status')!='measured'
                or row.get('side') not in ('toward','away')
                or not abs(row['minimum_distance_mm']-total)<=.001):
            raise ValueError(f'12 点第 {i} 条曲线的方向或距离不确定')
        signs.append(-1 if row['side']=='toward' else 1)
    return signs


def center_sides(document, measured, target, *, verify):
    """投影与偏置最近点的连线相对本件 12 点中心判向，只用于构造。"""
    from .section_pair_profiles import observe_offset_sides
    if not math.dist(measured['frame'],target['frame'])<1e-5:
        raise ValueError('12 点偏置草图与求解中心轴系不符')
    observation = observe_offset_sides(document,'12',{'vertices_mm':[target['center_uv_mm']]},
                                       measured['curves'],center_only=True)
    total = measured['q04_measurement']['configuration']['total_mm']
    directions = choose_signs(observation,total)
    if verify and any(sign!= -1 for sign in directions):
        raise ValueError('12 点偏置未朝向本件截面中心')
    return observation
