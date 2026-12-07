"""原生多重提取：消费调用方已绑定的当前文档面或边引用。

调用方负责选区语义、引用唯一性与settings校验。本模块不搜索参考件、
不拥有文档生命周期，不决定流程顺序或工程检查是否通过。
"""


def create(doc, support, name, references, settings):
    if not references:
        raise ValueError("Extraction requires explicit current-document references")
    factory = doc.Part.HybridShapeFactory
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

