"""曲面偏置原子操作：仅使用当前文档绑定，不自动选择或移除异常面。

调用方负责选区、面法向及异常面处置的工程依据。本操作创建关联特征，
不保存文档、不判断DS，也不把更新成功解释为完整区域厚度合格。
"""
import math
from ai_cad import native_bridge


def create(doc, container, name, reference, offset_mm, reverse_normal, *, native_run_dir, tricky_faces=()):
    """在已保存的绑定文档中创建Constant偏置；执行器提供新的原生报告目录。

    原生设置失败时不更新、不回退到COM默认类型；已有特征留给执行器处置。
    """
    if (isinstance(offset_mm, bool) or not isinstance(offset_mm, (int, float))
            or not math.isfinite(offset_mm) or offset_mm <= 0):
        raise ValueError('Offset must be positive finite millimetres')
    if type(reverse_normal) is not bool:
        raise ValueError('Offset orientation must be explicit')
    faces = tuple(tricky_faces)
    if reference is None or any(face is None for face in faces):
        raise ValueError('Current-document surface references are required')
    part = doc.Part
    feature = part.HybridShapeFactory.AddNewOffset(reference, float(offset_mm), reverse_normal, 0.0)
    feature.Name = name
    container.AppendHybridShape(feature)
    # 禁止CATIA自行移除新出现的异常面；只有调用方明确登记的列表可参与处理。
    feature.SuppressMode = False
    for face in faces:
        feature.AddTrickyFace(face)
    # COM默认创建在实测中读回为未定义的-1；由CAA明确类型并核对后才首次更新。
    native_bridge.set_surface_offset(doc, native_run_dir, target=name, field='constant')
    part.UpdateObject(feature)
    if feature.SuppressMode:
        raise ValueError('Automatic face suppression must remain disabled')
    return feature
