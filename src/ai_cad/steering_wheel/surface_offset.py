"""曲面偏置原子操作：仅使用当前文档绑定，不自动选择或移除异常面。

调用方负责选区、面法向及异常面处置的工程依据。本操作创建关联特征，
不保存文档、不判断DS，也不把更新成功解释为完整区域厚度合格。
"""
import math


def create(doc, container, name, reference, offset_mm, reverse_normal, *, tricky_faces=()):
    """登记明确的异常面后更新；失败原样返回，由执行器处置工作副本。"""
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
    part.UpdateObject(feature)
    if feature.SuppressMode:
        raise ValueError('Automatic face suppression must remain disabled')
    return feature
