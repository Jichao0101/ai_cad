"""在临时零件测量要求实体未被目标实体覆盖的体积，不修改两个源文件。"""
import math
from . import combine


def measure(app, target_path, required_path):
    """输入为同一全局坐标系下的实体；返回体积差，不推断表面光顺或制造合格。"""
    volumes = []
    for path in (target_path, required_path):
        source = app.Documents.Open(str(path))
        try:
            part = source.Part
            volume = float(source.GetWorkbench('SPAWorkbench').GetMeasurable(
                part.CreateReferenceFromObject(part.MainBody)).Volume) * 1e9
            if not math.isfinite(volume) or volume <= 0:
                raise ValueError('Coverage inputs must have positive finite solid volume')
            volumes.append(volume)
        finally:
            source.Close()
    target_volume, required_volume = volumes
    working = app.Documents.Add('Part')
    try:
        result = combine.create(app, working, [('target', target_path), ('required', required_path)])
        union_volume = float(result['volume_mm3'])
        difference = union_volume - target_volume
        # 保留有符号原始差值；小负数仅作为数值舍入处理，不改变流程中的业务阈值。
        tolerance = max(1e-6, target_volume * 1e-10)
        if not math.isfinite(union_volume) or difference < -tolerance:
            raise ValueError('Coverage union volume is invalid or smaller than target volume')
        if difference > required_volume + tolerance:
            raise ValueError('Uncovered volume exceeds required solid volume')
        return {'target_volume_mm3': target_volume, 'union_volume_mm3': union_volume,
                'required_volume_mm3': required_volume,
                'raw_volume_difference_mm3': difference,
                'uncovered_volume_mm3': max(0.0, difference),
                'numerical_tolerance_mm3': tolerance, 'method': 'union_minus_target'}
    finally:
        working.Close()
