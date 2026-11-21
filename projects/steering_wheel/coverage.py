"""在临时零件测量要求实体未被目标实体覆盖的体积，不修改两个源文件。"""
import math


def measure(app, target_path, required_path):
    """输入为同一全局坐标系下的实体；返回体积差，不推断表面光顺或制造合格。"""
    working = app.Documents.Add('Part')
    try:
        part = working.Part
        volumes = []
        copied_volumes = []
        for role, path in [('target', target_path), ('required', required_path)]:
            source = app.Documents.Open(str(path))
            try:
                source_part = source.Part
                volume = float(source.GetWorkbench('SPAWorkbench').GetMeasurable(
                    source_part.CreateReferenceFromObject(source_part.MainBody)).Volume) * 1e9
                if not math.isfinite(volume) or volume <= 0:
                    raise ValueError('Coverage inputs must have positive finite solid volume')
                selection = source.Selection
                selection.Clear(); selection.Add(source_part.MainBody)
                try: selection.Copy()
                finally: selection.Clear()
                working.Activate()
                before = part.Bodies.Count
                selection = working.Selection
                selection.Clear(); selection.Add(part)
                try: selection.PasteSpecial('CATPrtResultWithOutLink')
                finally: selection.Clear()
                part.Update()
                if part.Bodies.Count != before + 1:
                    raise ValueError('Expected one isolated coverage input Body')
                body = part.Bodies.Item(part.Bodies.Count)
                body.Name = 'Coverage_' + role
                copied = float(working.GetWorkbench('SPAWorkbench').GetMeasurable(
                    part.CreateReferenceFromObject(body)).Volume) * 1e9
                if not math.isfinite(copied) or abs(volume-copied)>max(1e-6, volume*1e-9):
                    raise ValueError('Isolated coverage input volume differs from source')
                volumes.append(volume); copied_volumes.append(copied)
            finally:
                source.Close()
            part.InWorkObject = part.MainBody
            part.ShapeFactory.AddNewAdd(body)
            part.Update()
        target_volume, required_volume = volumes
        union_volume = float(working.GetWorkbench('SPAWorkbench').GetMeasurable(
            part.CreateReferenceFromObject(part.MainBody)).Volume) * 1e9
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
                'numerical_tolerance_mm3': tolerance, 'method': 'isolated_result_union_minus_target',
                'copied_target_volume_mm3': copied_volumes[0],
                'copied_required_volume_mm3': copied_volumes[1]}
    finally:
        working.Close()
