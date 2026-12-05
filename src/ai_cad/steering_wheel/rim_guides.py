"""K20轮圈引导：在本运行A面上重新绑定边，再关联提取、外推和分段。

选择器来自明确版本的样件拓扑测量，不是任意新CAS的自动选边规则。
只操作调用者持有的工作Part；不保存文档、不拥有流程状态或修改工程阈值。
"""
import math
import re

from .inputs import resolve_object


CONTAINER = 'B30_RimGuides'


def _values(measurable, method, count):
    import pythoncom
    import win32com.client
    value = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.0]*count)
    measurable._oleobj_.Invoke(measurable._oleobj_.GetIDsOfNames(method), 0, 1, 0, value)
    result = list(value.value)
    if not all(math.isfinite(v) for v in result):
        raise ValueError('Non-finite guide geometry')
    return result


def _interval(cuts):
    if not isinstance(cuts, list) or not 1 <= len(cuts) <= 2:
        raise ValueError('Guide trim requires one or two explicit cuts')
    low, high = 0.0, 1.0
    for cut in cuts:
        if set(cut) != {'ratio', 'reverse', 'orientation'}:
            raise ValueError('Each trim cut requires ratio, reverse and orientation')
        ratio = cut['ratio']
        if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not math.isfinite(ratio) or not 0 < ratio < 1:
            raise ValueError('Trim ratio must be strictly between zero and one')
        if type(cut['reverse']) is not bool or type(cut['orientation']) is not int or cut['orientation'] not in (-1, 1):
            raise ValueError('Trim direction must be explicit')
        position = 1-ratio if cut['reverse'] else ratio
        if cut['orientation'] == -1:
            low = max(low, position)
        else:
            high = min(high, position)
    if low >= high:
        raise ValueError('Trim cuts have no retained interval')
    return low, high


def validate(parameters):
    if set(parameters) != {'surface_path', 'guides'} or not isinstance(parameters['guides'], dict) or not parameters['guides']:
        raise ValueError('Rim guides require surface_path and named guide definitions')
    expected = {'propagation', 'complementary', 'federated', 'distance_threshold', 'angular_threshold',
                'curvature_threshold', 'distance_active', 'angular_active', 'curvature_active'}
    for name, spec in parameters['guides'].items():
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', name) or set(spec) != {'edges', 'constraint', 'extension', 'cuts'}:
            raise ValueError('Invalid named guide definition')
        if not isinstance(spec['edges'], list) or not spec['edges']:
            raise ValueError('Explicit edge selectors required')
        for edge in spec['edges']:
            if set(edge) != {'length_mm', 'samples_mm'} or len(edge['samples_mm']) != 9:
                raise ValueError('Edge selector requires length and three sampled positions')
            if any(isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v)
                   for v in [edge['length_mm'], *edge['samples_mm']]) or edge['length_mm'] <= 0:
                raise ValueError('Invalid edge selector geometry')
        constraint = spec['constraint']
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
        extension = spec['extension']
        if extension is not None:
            if set(extension) != {'boundary_end', 'length_mm', 'continuity', 'assemble'}:
                raise ValueError('Curve extension requires explicit end, length, continuity and assembly')
            if (type(extension['boundary_end']) is not int or extension['boundary_end'] not in (0, 1)
                    or type(extension['continuity']) is not int or extension['continuity'] not in (0, 1)
                    or extension['assemble'] is not True):
                raise ValueError('Unsupported curve extension policy')
            value = extension['length_mm']
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError('Extrapolation length must be positive finite millimetres')
        _interval(spec['cuts'])


def _match_edge(selector, candidates):
    """位置/长度双重匹配且必须唯一；不依赖旧BRep字符串或枚举顺序。"""
    matches = []
    a = selector['samples_mm']
    for index, edge in enumerate(candidates):
        if abs(edge['length_mm']-selector['length_mm']) > 1e-5:
            continue
        b = edge['samples_mm']
        error = min(max(math.dist(a[i:i+3], b[i:i+3]) for i in (0,3,6)),
                    max(math.dist(a[i:i+3], b[6-i:9-i]) for i in (0,3,6)))
        if error <= 1e-5:
            matches.append(index)
    if len(matches) != 1:
        raise ValueError('Expected one actual A-surface edge; found ' + str(len(matches)))
    return matches[0]


def _topology(doc, feature, kind):
    selection = doc.Selection
    selection.Clear()
    selection.Add(feature)
    try:
        selection.Search('Topology.'+kind+',sel')
        return [selection.Item2(i).Reference for i in range(1, selection.Count2+1)]
    finally:
        selection.Clear()


def _editable_edge_name(name):
    """保留当前实际边的完整有界拓扑，不将搜索句柄直接交给多重提取编辑接口。"""
    kinds = {'Selection_REdge:(': ('REdge', 'Edge:('),
             'Selection_BorderREdge:(': ('BorderREdge', 'BEdge:('),
             'Selection_WireREdge:(': ('WireREdge', 'Wire:(' if ':(Wire:(' in name else 'WireEdge:(')}
    for prefix, (kind, token) in kinds.items():
        if not name.startswith(prefix):
            continue
        start = len(prefix)
        if not name.startswith(token, start):
            raise ValueError('Unrecognized selected edge topology')
        depth = 0
        for end in range(start+len(token)-1, len(name)):
            depth += (name[end] == '(') - (name[end] == ')')
            if depth == 0:
                return (kind+':('+name[start:end+1]+';WithPermanentBody;WithoutBuildError;'
                        'WithSelectingFeatureSupport;MFBRepVersion_CXR15)')
        raise ValueError('Unbalanced selected edge topology')
    raise ValueError('Unsupported selected edge reference')


def _extract(doc, support, name, references, settings):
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
        raise ValueError('Extraction constraint table does not match bound edges')
    return feature


def _extend(doc, support, name, curve, settings):
    part = doc.Part
    spa = doc.GetWorkbench('SPAWorkbench')
    measurable = spa.GetMeasurable(part.CreateReferenceFromObject(curve))
    samples = _values(measurable, 'GetPointsOnCurve', 9)
    expected = samples[:3] if settings['boundary_end'] == 0 else samples[6:9]
    matches = [ref for ref in _topology(doc, curve, 'CGMVertex')
               if math.dist(_values(spa.GetMeasurable(ref), 'GetPoint', 3), expected) < 1e-5]
    if len(matches) != 1:
        raise ValueError('Extrapolation boundary must be a unique native endpoint')
    feature = part.HybridShapeFactory.AddNewExtrapolLength(matches[0], part.CreateReferenceFromObject(curve), settings['length_mm'])
    feature.ContinuityType = settings['continuity']
    feature.SetAssemble(settings['assemble'])
    feature.Name = name+'_Extended'
    support.AppendHybridShape(feature)
    part.UpdateObject(feature)
    return feature


def create(doc, parameters):
    """生成三类原生操作；选边失败发生在创建容器之前，禁止模糊选择首个候选。"""
    validate(parameters)
    part = doc.Part
    if any(part.HybridBodies.Item(i).Name == CONTAINER for i in range(1, part.HybridBodies.Count+1)):
        raise ValueError('Rim guides already exist; update parameters or use a fresh run copy')
    surface = resolve_object(part, parameters['surface_path'])
    spa = doc.GetWorkbench('SPAWorkbench')
    candidates = []
    for reference in _topology(doc, surface, 'CGMEdge'):
        measured = spa.GetMeasurable(reference)
        candidates.append({'reference': reference, 'length_mm': float(measured.Length),
                           'samples_mm': _values(measured, 'GetPointsOnCurve', 9)})
    bindings = {name: [_match_edge(edge, candidates) for edge in spec['edges']]
                for name, spec in parameters['guides'].items()}
    if any(len(set(indices)) != len(indices) for indices in bindings.values()):
        raise ValueError('Duplicate edge in a guide selection')
    support = part.HybridBodies.Add()
    support.Name = CONTAINER
    part.InWorkObject = support
    factory, reference = part.HybridShapeFactory, part.CreateReferenceFromObject
    for name, spec in parameters['guides'].items():
        # 借鉴历史案例的句柄转换，但绑定当前A面的拓扑与上下文，不导入案例代码或旧BRep编号。
        references = [part.CreateReferenceFromBRepName(_editable_edge_name(candidates[i]['reference'].DisplayName), surface)
                      for i in bindings[name]]
        curve = _extract(doc, support, name, references, spec['constraint'])
        if spec['extension'] is not None:
            curve = _extend(doc, support, name, curve, spec['extension'])
        points = []
        for index, cut in enumerate(spec['cuts'], 1):
            point = factory.AddNewPointOnCurveFromPercent(reference(curve), float(cut['ratio']), cut['reverse'])
            point.Name = name+'_Cut'+str(index)
            support.AppendHybridShape(point)
            part.UpdateObject(point)
            points.append(point)
        feature = factory.AddNewHybridSplit(reference(curve), reference(points[0]), spec['cuts'][0]['orientation'])
        for point, cut in zip(points[1:], spec['cuts'][1:]):
            feature.AddCuttingElem(reference(point), cut['orientation'])
        feature.Name = name+'_Trimmed'
        support.AppendHybridShape(feature)
        part.UpdateObject(feature)
    part.Update()
    return measure(doc, parameters)


def measure(doc, parameters):
    """读回实际长度、端点及比例；技术容差0.001mm不代表工程/DS许可范围。"""
    validate(parameters)
    part = doc.Part
    shapes = part.HybridBodies.Item(CONTAINER).HybridShapes
    spa = doc.GetWorkbench('SPAWorkbench')
    result = {'guides': {}, 'up_to_date': 1}
    for name, spec in parameters['guides'].items():
        curve = shapes.Item(name+'_Extended' if spec['extension'] else name+'_Extract')
        raw = shapes.Item(name+'_Extract')
        final = shapes.Item(name+'_Trimmed')
        measured = spa.GetMeasurable(part.CreateReferenceFromObject(final))
        length = float(spa.GetMeasurable(part.CreateReferenceFromObject(curve)).Length)
        raw_length = float(spa.GetMeasurable(part.CreateReferenceFromObject(raw)).Length)
        if abs(raw_length-sum(edge['length_mm'] for edge in spec['edges'])) > .001:
            raise ValueError('Extracted curve length differs from the actual bounded input edges')
        cuts = []
        for index, cut in enumerate(spec['cuts'], 1):
            point = shapes.Item(name+'_Cut'+str(index))
            if point.Orientation != (-1 if cut['reverse'] else 1):
                raise ValueError('Native guide point direction differs from its declaration')
            if abs(point.Ratio.Value-cut['ratio']) > 1e-9:
                raise ValueError('Native guide point ratio differs from requested parameter')
            cuts.append({**cut, 'ratio': point.Ratio.Value})
        low, high = _interval(cuts)
        trimmed = float(measured.Length)
        if abs(trimmed-length*(high-low)) > .001:
            raise ValueError('Trimmed length differs from declared retained interval')
        if spec['extension'] is not None:
            extension = float(curve.GetLength(1).Value)
            if abs(extension-spec['extension']['length_mm']) > 1e-6:
                raise ValueError('Native curve extension differs from requested parameter')
            if abs(length-raw_length-extension) > .001:
                raise ValueError('Assembled curve extension has inconsistent length')
        result['guides'][name] = {'raw_length_mm': raw_length, 'extended_length_mm': length,
            'trimmed_length_mm': trimmed, 'samples_mm': _values(measured, 'GetPointsOnCurve', 9),
            'cut_ratios': [c['ratio'] for c in cuts], 'retained_interval': [low, high],
            'constraint_count': raw.GetNbConstraints(), 'cutting_elements': final.GetNbCuttingElem()}
        result['up_to_date'] &= int(part.IsUpToDate(final))
    return result
