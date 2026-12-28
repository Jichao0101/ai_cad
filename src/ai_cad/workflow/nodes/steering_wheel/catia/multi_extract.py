"""原生多重提取：消费调用方已绑定的当前文档面或边引用。

调用方负责选区语义与引用唯一性；参数校验由本模块与基础步骤共用。本模块不搜索参考件、
不拥有文档生命周期，不决定流程顺序或工程检查是否通过。
"""
from ai_cad.operators.cad.construction import ops


import math


def validate_settings(constraint):
    """在任何CAD修改前验证完整提取设置，复用当前基础步骤的允许范围。"""
    if not isinstance(constraint, dict):
        raise ValueError('Extraction settings must be an explicit mapping')
    expected = {'propagation', 'complementary', 'federated', 'distance_threshold', 'angular_threshold',
                'curvature_threshold', 'distance_active', 'angular_active', 'curvature_active'}
    if set(constraint) != expected:
        raise ValueError('All extraction constraint settings must be explicit')
    if type(constraint['propagation']) is not int or constraint['propagation'] not in (1, 2, 3):
        raise ValueError('Invalid extraction propagation')
    for key in ['complementary', 'federated', 'distance_active', 'angular_active', 'curvature_active']:
        if type(constraint[key]) is not bool:
            raise ValueError('Extraction flags must be explicit booleans')
    for key in ['distance_threshold', 'angular_threshold', 'curvature_threshold']:
        value = constraint[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError('Invalid extraction tolerance')


def create(doc, support, name, references, settings):
    validate_settings(settings)
    if not references or any(reference is None for reference in references):
        raise ValueError("Extraction requires explicit current-document references")
    factory = ops().wireframe(doc.Part)
    feature = factory.AddNewExtractMulti(references[0])
    feature.Name = name+'_Extract'
    support.AppendHybridShape(feature)
    # 历史实现已证明工厂不会填充约束表，位置1也须显式登记。
    for position, reference in enumerate(references, 1):
        feature.AddConstraintTolerant(reference, settings['propagation'], settings['complementary'], settings['federated'],
            settings['distance_threshold'], settings['angular_threshold'], settings['curvature_threshold'], position)
        for label in ['Distance', 'Angular', 'Curvature']:
            getattr(feature, 'Set'+label+'ThresholdActivity')(position, settings[label.lower()+'_active'])
    doc.Part.UpdateObject(feature)
    if feature.GetNbConstraints() != len(references):
        raise ValueError('Extraction constraint table does not match bound references')
    return feature
