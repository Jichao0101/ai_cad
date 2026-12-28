class InputSelectionError(ValueError):
    """输入对象或选区不再满足角色要求，阶段副本尚未保存。"""
    def __init__(self, role, message):
        super().__init__(message)
        self.role = role


def selected_edge(role, selector, candidates):
    """只在读取到有效候选池后区分零匹配与多解，保留需纠正的具体角色。"""
    from ai_cad.domain.steering_wheel.guide_chain import matching_edges
    indices = matching_edges(selector,candidates)
    if len(indices) != 1:
        detail = f'有 {len(indices)} 条匹配边' if indices else '没有匹配边'
        raise InputSelectionError(role, f'{role}在当前几何中{detail}，请重新载入设计输入以更新自动识别结果。')
    return indices[0]


def resolve_object(part,path):
    """逐层匹配名称且要求唯一；不采用FindObjectByName的首个同名结果。"""
    current=part
    allowed={'Bodies','Shapes','Sketches','HybridSketches','HybridBodies','HybridShapes','AxisSystems','Parameters'}
    if not isinstance(path,list) or not path:raise ValueError('Object path must contain collection/name segments')
    for segment in path:
        if segment.get('collection') not in allowed or not isinstance(segment.get('name'),str):
            raise ValueError('Invalid object path segment')
        collection=getattr(current,segment['collection'])
        matches=[collection.Item(i) for i in range(1,collection.Count+1) if collection.Item(i).Name==segment['name']]
        if len(matches)!=1:raise ValueError('Expected unique object: '+segment['name']+'; found '+str(len(matches)))
        current=matches[0]
    return current
