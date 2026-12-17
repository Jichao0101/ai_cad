"""K20轮圈引导：在本运行A面上重新绑定边，再关联提取、外推和分段。

选择器来自明确版本的样件拓扑测量，不是任意新CAS的自动选边规则。
只操作调用者持有的工作Part；不保存文档、不拥有流程状态或修改工程阈值。
"""
import math
import re

from ai_cad.guide_chain import chain_geometry, clock_chains, shared_contour
from .inputs import resolve_object, selected_edge, InputSelectionError
from . import multi_extract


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


def validate(parameters, *, solve_crossing=False):
    if 'boundary_checks' in parameters:
        groups = parameters['boundary_checks']
        if not isinstance(groups,dict) or set(groups) != {'middle','baffle'} or any(
                not isinstance(edges,list) or len(edges)!=2 for edges in groups.values()):
            raise ValueError('辐条预检需要中间段和辐板段各两条源边')
    if type(parameters.get('trim_on_source',False)) is not bool:
        raise ValueError('Invalid guide trim reference')
    if set(parameters)-{'boundary_checks','trim_on_source'} != {'surface_path', 'guides'} or not isinstance(parameters['guides'], dict) or not parameters['guides']:
        raise ValueError('Rim guides require surface_path and named guide definitions')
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
        chain_geometry(spec['edges'])
        multi_extract.validate_settings(spec['constraint'])
        extension = spec['extension']
        if extension is not None:
            if set(extension) != {'boundary_end', 'length_mm', 'continuity', 'assemble'}:
                raise ValueError('Curve extension requires explicit end, length, continuity and assembly')
            if (type(extension['boundary_end']) is not int or extension['boundary_end'] not in (0, 1)
                    or type(extension['continuity']) is not int or extension['continuity'] not in (0, 1)
                    or extension['assemble'] is not True):
                raise ValueError('Unsupported curve extension policy')
            value = extension['length_mm']
            if solve_crossing and name in ('twelve','six'):
                if value is not None:
                    raise ValueError('不能同时指定跨面余量和外推总长')
            elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError('Extrapolation length must be positive finite millimetres')
        _interval(spec['cuts'])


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


def _orientation(samples, tips):
    """方向决定外推端和保留段。只有两端均吻合才允许使用或反向。"""
    actual = (samples[:3], samples[6:9])
    def matches(pair):
        return all(math.dist(a, b) <= .001 for a, b in zip(actual, pair))
    forward, backward = matches(tips), matches(tips[::-1])
    if forward == backward:
        raise ValueError('引导线端点与所选边链不一致或方向不唯一')
    return -1 if backward else 1


def _oriented(doc, support, name, raw, tips, create=False):
    part = doc.Part
    spa = doc.GetWorkbench('SPAWorkbench')
    def direction(curve):
        measurement = spa.GetMeasurable(part.CreateReferenceFromObject(curve))
        return _orientation(_values(measurement, 'GetPointsOnCurve', 9), tips)
    if direction(raw) == 1:
        return raw, False
    if create:
        curve = part.HybridShapeFactory.AddNewInverse(part.CreateReferenceFromObject(raw), -1)
        curve.Name = name+'_Oriented'
        support.AppendHybridShape(curve)
        part.UpdateObject(curve)
    else:
        curve = support.HybridShapes.Item(name+'_Oriented')
    if direction(curve) != 1:
        raise ValueError(name+' 引导线反向后端点仍不一致')
    return curve, True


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


def crossing_extension(start, margin, endpoint):
    """以原生外推曲线端点到平面的有向距离求交。仅接受局部严格单调的延伸。"""
    tol = 1e-5
    on_plane = .001
    automatic = margin is None
    if automatic:
        # 半程复测也要越过 CATIA 的端点合并容差。
        margin = 4 * on_plane
    if not all(type(v) in (float,int) and math.isfinite(v) for v in (start,margin)) or margin <= tol:
        raise ValueError('跨面余量须为大于数值容差的有限正数')
    if start >= margin or (automatic and start > on_plane):
        return dict(start_mm=start, margin_mm=None if automatic else margin,
                    length_mm=0., mode='already_clear', automatic=automatic)
    # 端点是否落面沿用 _orientation 的 0.001 mm 建模容差，避免创建亚容差外推特征。
    if start > on_plane:
        raise ValueError('源边已越界但无法从投影确认弧长余量，请明确外推总长')
    samples = {0.:start}
    def at(length):
        if length not in samples:
            value = endpoint(length)
            if not math.isfinite(value):
                raise ValueError('外推端点读数无效')
            for x,y in samples.items():
                if (value-y)*(length-x) <= 0 or abs(value-y)>abs(length-x)+.001:
                    raise ValueError(f'外推端点移动反向、相切或存在多解风险：{x:g}→{y:g}, {length:g}→{value:g}')
            samples[length]=value
        return samples[length]
    root = 0.
    if start < -on_plane:
        lo, hi = 0., -start+margin
        for _ in range(5):
            if at(hi) >= 0:
                break
            lo, hi = hi, hi*2
        else:
            raise ValueError('有限外推范围内未找到对称面交点')
        for _ in range(18):
            root = lo - at(lo)*(hi-lo)/(at(hi)-at(lo))
            residual = at(root)
            if abs(residual) <= tol:
                break
            if residual < 0:
                lo = root
            else:
                hi = root
        else:
            raise ValueError('外推到对称面的弧长未收敛')
    # 用实测投影控制数值越界，弧长只作为试探量。两处不共用外推长度。
    attempts = []
    if automatic:
        for _ in range(10):
            projected = at(root + margin)
            attempts.append(dict(arc_mm=margin, projection_mm=projected))
            if projected > on_plane and at(root + margin/2) > 0:
                break
            margin *= 2
        else:
            raise ValueError('有限搜索未找到稳定越界的引导端点')
    total = root + margin
    # 两侧单独求解。检查交点前后，拒绝可见的方向反转。
    if root and at(root/2) >= 0:
        raise ValueError('延伸段出现更早的交点')
    if at(root+margin/2) <= 0 or at(total) <= tol:
        raise ValueError('外推后未形成有效越界')
    return dict(start_mm=start,margin_mm=margin,to_plane_mm=root,length_mm=total,
                end_mm=at(total),mode='crossing_plus_margin',automatic=automatic,
                attempts=attempts)


def _extend_to_plane(doc,support,name,curve,settings,plane):
    part = doc.Part
    spa = doc.GetWorkbench('SPAWorkbench')
    def distance(feature):
        measured = spa.GetMeasurable(part.CreateReferenceFromObject(feature))
        i = 6*settings['boundary_end']
        pt = _values(measured,'GetPointsOnCurve',9)[i:i+3]
        return sum((a-b)*c for a,b,c in zip(pt,plane['origin_mm'],plane['outward']))
    feature = None
    def endpoint(length):
        nonlocal feature
        if feature is None:
            feature = _extend(doc,support,name,curve,dict(settings,length_mm=length))
        else:
            feature.GetLength(1).Value = length
            part.UpdateObject(feature)
        return distance(feature)
    record = crossing_extension(distance(curve),plane['margin_mm'],endpoint)
    length = record['length_mm']
    if not length:
        return curve,record
    if abs(feature.GetLength(1).Value-length)>1e-7:
        if abs(endpoint(length)-record['end_mm'])>1e-5:
            raise ValueError('外推求解后端点复测不一致')
    return feature,record


def bind_surface_selections(parameters, candidates):
    """复用一次拓扑枚举，创建容器前核对引导链和后续切除边界。"""
    if not candidates or any(not math.isfinite(edge['length_mm']) or edge['length_mm'] <= 0
                             or len(edge['samples_mm'])!=9 or not all(map(math.isfinite,edge['samples_mm']))
                             for edge in candidates):
        raise ValueError('无法完整读取 A 面边集合，请核对几何测量结果')
    labels = {'twelve':'12 点引导', 'nine':'9 点引导', 'six':'6 点引导',
              'middle':'辐条中间段切除', 'baffle':'辐板段切除'}
    def bind(name, edges):
        role = labels.get(name,name)
        indices = [selected_edge(f'{role}第 {i} 条边',edge,candidates) for i,edge in enumerate(edges,1)]
        if len(set(indices)) != len(indices):
            raise InputSelectionError(role,role+'的多条选边指向同一条实际边，自动识别未通过。')
        return indices
    shared = shared_contour(parameters['guides'])
    if shared:
        specs = parameters['guides']
        if not specs['twelve']['constraint'] == specs['nine']['constraint'] == specs['six']['constraint']:
            raise ValueError('连续半圈的提取设置必须相同')
        indices = bind('连续半圈',specs['nine']['edges'])
        bindings = dict.fromkeys(specs,indices)
    else:
        bindings = {name:bind(name,spec['edges']) for name,spec in parameters['guides'].items()}
    if not shared and set(bindings) == {'twelve', 'nine', 'six'}:
        try:
            clock_chains({k: [candidates[i] for i in ids] for k,ids in bindings.items()})
        except ValueError as exc:
            raise InputSelectionError('轮圈引导', str(exc)) from exc
    for name,edges in parameters.get('boundary_checks',{}).items():
        bind(name,edges)
    return bindings


def solve_station(length, project, name, limit=1.):
    """按有向投影在曲线上求设计截面的站位。"""
    if not math.isfinite(length) or length <= 0:
        raise ValueError(name+' 原始弧长无效')
    # 先核对跨面方向及采样单调性，再在相邻采样间插值。
    samples = [(limit*i/4, project(limit*i/4)) for i in range(5)]
    def valid(a, b):
        return 0 < b[1]-a[1] <= (b[0]-a[0])*length+.001
    if not all(valid(a,b) for a,b in zip(samples,samples[1:])):
        raise InputSelectionError(name,name+' 投影反向、非单调或与原始弧长不符，请核对引导链')
    if not samples[0][1] < 0 < samples[-1][1]:
        raise InputSelectionError(name,name+' 原始引导链未跨越设计截面')
    lo, hi = next((a,b) for a,b in zip(samples,samples[1:]) if a[1] <= 0 <= b[1])
    for _ in range(20):
        r = lo[0] - lo[1]*(hi[0]-lo[0])/(hi[1]-lo[1])
        value = project(r)
        if not math.isfinite(value):
            raise ValueError(name+' 站位投影无效')
        if abs(value) <= 1e-5:
            return r
        if not valid(lo,(r,value)) or not valid((r,value),hi):
            raise InputSelectionError(name,name+' 站位求解遇到非单调投影')
        if value < 0:
            lo = r,value
        else:
            hi = r,value
    raise ValueError(name+' 站位未在限定次数内收敛')


def station_cuts(station, overrides, span):
    """在本站两侧取相同弧长，显式试验只覆盖其对应切口。"""
    low = overrides.get('nine_cut_1', station-span)
    high = overrides.get('nine_cut_2', station+span)
    if not 0 < low < station < high < 1:
        raise InputSelectionError('nine','9 点切口越界或未包住站位，请核对选边或试验比例')
    return low,high


def trim_topology(guides):
    """F17：三个选区首尾连续时，百分比按整条原线计。"""
    from ai_cad.guide_chain import TOLERANCE
    ordered = [guides[k]['edges'] for k in ('twelve','nine','six')]
    if shared_contour(guides):
        return sum(edge['length_mm'] for edge in ordered[0])
    tips = [chain_geometry(group)[1] for group in ordered]
    links = [math.dist(a[1], b[0]) <= TOLERANCE for a,b in zip(tips,tips[1:])]
    if all(links):
        chain_geometry([edge for group in ordered for edge in group])
        return sum(edge['length_mm'] for group in ordered for edge in group)
    if any(links):
        raise InputSelectionError('轮圈引导','只有一处选区相连，无法选择三段或整段弧长规则')
    return None


def cut_ratios(name, station_mm, raw_mm, plan):
    """站位从原始起算端量取。在外推段上时为负，外推不计入比例分母。"""
    total = raw_mm if plan.get("shared") else plan['continuous_mm']
    if (not math.isfinite(station_mm) or not math.isfinite(raw_mm) or raw_mm <= 0
            or total is not None and (not math.isfinite(total) or total < raw_mm)):
        raise ValueError('引导线站位或原始弧长无效')
    overrides = plan['overrides']
    if name == 'nine':
        span = .30 if total is None else .20*total/raw_mm
        if 'nine_half_span_mm' in plan:
            value = plan['nine_half_span_mm']
            if (not plan.get('shared') or {'nine_cut_1','nine_cut_2'} & overrides.keys()
                    or type(value) not in (float,int) or not math.isfinite(value) or value <= 0):
                raise ValueError('连续半圈单侧跨度无效或与指定切口冲突')
            span = value/raw_mm
        return station_cuts(station_mm/raw_mm, overrides, span)
    span_mm = .60*raw_mm if total is None else .15*total
    ratio = overrides.get(name+'_cut_1', (station_mm+span_mm)/raw_mm)
    if not 0 < ratio < 1 or ratio*raw_mm <= station_mm:
        raise InputSelectionError(name,'切口超出所选原始弧或未保留截面站位，请核对引导选区')
    return (ratio,)


def _station_projection(point, plan, name):
    from .datum import dot
    normal = plan['normal' if name == 'nine' else 'toward_nine']
    return dot([a-b for a,b in zip(point,plan['origin_mm'])], normal)


def _station_radius(point, plan, name):
    """到截面距离为零时，仍须区分同一直径上的两个交点。"""
    from .datum import dot
    delta = [a-b for a,b in zip(point, plan['origin_mm'])]
    axis = plan['toward_nine'] if name == 'nine' else plan['normal']
    radius = dot(delta, axis) * (-1 if name == 'twelve' else 1)
    if not math.isfinite(radius) or radius <= 1e-5:
        raise InputSelectionError(name, '站位与局部轴向不符，请复核 12 点负 X、6 点正 X 和 9 点选边方向')
    return radius


def _create_station(doc, support, name, curve, source, spec, plan):
    part = doc.Part
    ref = part.CreateReferenceFromObject
    spa = doc.GetWorkbench('SPAWorkbench')
    measurable = spa.GetMeasurable(ref(curve))
    length = float(measurable.Length)
    raw = float(spa.GetMeasurable(ref(source)).Length)
    ends = _values(measurable, 'GetPointsOnCurve', 9)
    reverse = spec['cuts'][0]['reverse']
    feature = part.HybridShapeFactory.AddNewPointOnCurveFromPercent(ref(curve), .5, reverse)
    feature.Name = name+'_Station'
    support.AppendHybridShape(feature)

    def project(ratio):
        if ratio in (0,1):
            xyz = ends[:3] if ratio == int(reverse) else ends[6:]
        else:
            feature.Ratio.Value = ratio
            part.UpdateObject(feature)
            xyz = _values(spa.GetMeasurable(ref(feature)), 'GetPoint', 3)
        return _station_projection(xyz, plan, name)

    # 整条半圈在两端都靠近对称面。仅在本站保留段内求交，排除另一端。
    limit = .15 if plan.get('shared') and name != 'nine' else 1.
    ratio = solve_station(length, project, name, limit)
    _station_radius(_values(spa.GetMeasurable(ref(feature)), 'GetPoint', 3), plan, name)
    station_mm = ratio*length - (length-raw)
    for cut, value in zip(spec['cuts'], cut_ratios(name,station_mm,raw,plan)):
        cut['ratio'] = value


def read_stations(doc, plan, measured):
    part = doc.Part
    shapes = part.HybridBodies.Item(CONTAINER).HybridShapes
    spa = doc.GetWorkbench('SPAWorkbench')
    result = {}
    for name,guide in measured['guides'].items():
        point = shapes.Item(name+'_Station')
        xyz = _values(spa.GetMeasurable(part.CreateReferenceFromObject(point)), 'GetPoint', 3)
        radius = _station_radius(xyz, plan, name)
        residual = _station_projection(xyz, plan, name)
        raw, length = guide['raw_length_mm'], guide['extended_length_mm']
        station_mm = float(point.Ratio.Value)*length - (length-raw)
        expected = cut_ratios(name,station_mm,raw,plan)
        if (not part.IsUpToDate(point) or abs(residual) > 1e-5
                or math.dist(expected,guide['cut_ratios'])*raw > .001):
            raise ValueError(name+' 站位或分割弧长与设计截面不一致')
        result[name] = dict(station_ratio=station_mm/raw, point_mm=xyz, residual_mm=residual, radius_mm=radius,
                            source_length_mm=raw, cut_ratios=guide['cut_ratios'],
                            continuous_mm=raw if plan.get('shared') else plan['continuous_mm'],
                            overrides=plan['overrides'])
    if plan.get('shared'):
        lo, hi = result['nine']['cut_ratios']
        if not result['twelve']['cut_ratios'][0] < lo < hi < 1-result['six']['cut_ratios'][0]:
            raise InputSelectionError('轮圈引导','连续半圈分段重叠或未留桥接区域')
    return result


def create(doc, parameters, *, crossing_plan=None, station_plan=None):
    """生成三类原生操作；选边失败发生在创建容器之前，禁止模糊选择首个候选。"""
    validate(parameters,solve_crossing=crossing_plan is not None)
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
    bindings = bind_surface_selections(parameters,candidates)
    shared = shared_contour(parameters['guides'])
    if shared != bool(station_plan and station_plan.get('shared')):
        raise ValueError('连续半圈选区与站位方案不一致')
    support = part.HybridBodies.Add()
    support.Name = CONTAINER
    part.InWorkObject = support
    factory, reference = part.HybridShapeFactory, part.CreateReferenceFromObject
    solved = {}
    shared_curve = None
    for name, spec in parameters['guides'].items():
        # 借鉴历史案例的句柄转换，但绑定当前A面的拓扑与上下文，不导入案例代码或旧BRep编号。
        if shared_curve is None:
            source_name = 'continuous' if shared else name
            references = [part.CreateReferenceFromBRepName(_editable_edge_name(candidates[i]['reference'].DisplayName), surface)
                          for i in bindings[name]]
            raw = multi_extract.create(doc, support, source_name, references, spec['constraint'])
            _, tips = chain_geometry(spec['edges'])
            curve, _ = _oriented(doc, support, source_name, raw, tips, create=True)
            if shared:
                shared_curve = curve
        else:
            curve = shared_curve
        source_curve = curve
        if spec['extension'] is not None:
            if crossing_plan and name in ('six','twelve'):
                settings = spec['extension']
                curve, record = _extend_to_plane(doc,support,name,curve,settings,crossing_plan)
                solved[name] = record
                spec['extension'] = dict(settings,length_mm=record['length_mm']) if record['length_mm'] else None
            else:
                curve = _extend(doc, support, name, curve, spec['extension'])
        if station_plan:
            _create_station(doc,support,name,curve,source_curve,spec,station_plan)
        cut_curve = source_curve if parameters.get('trim_on_source') else curve
        points = []
        for index, cut in enumerate(spec['cuts'], 1):
            point = factory.AddNewPointOnCurveFromPercent(reference(cut_curve), float(cut['ratio']), cut['reverse'])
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
    measured = measure(doc, parameters)
    if station_plan:
        measured["stations"] = read_stations(doc, station_plan, measured)
    if solved:
        measured['extension_solutions'] = solved
    measured['edge_preflight'] = {
        'candidate_count':len(candidates),
        'guide_counts':{name:len(indices) for name,indices in bindings.items()},
        'boundary_counts':{name:len(edges) for name,edges in parameters.get('boundary_checks',{}).items()},
    }
    return measured


def verify_reopened(before, after):
    """重开后重新测量约束和两端，内部采样参数化允许变化。"""
    if not after['up_to_date'] or before['guides'].keys() != after['guides'].keys():
        raise ValueError('重开后引导线缺失或未更新')
    for name, initial in before['guides'].items():
        current = after['guides'][name]
        for key in ('raw_length_mm', 'extended_length_mm', 'trimmed_length_mm'):
            if not math.isclose(initial[key], current[key], rel_tol=0, abs_tol=.001):
                raise ValueError(name+' 重开后引导线长度改变')
        for key in ('cut_ratios','retained_interval','trim_reference'):
            if initial.get(key) != current.get(key):
                raise ValueError(name+' 重开后分段比例或保留区间改变')
        if current['inverted'] != initial['inverted'] or _orientation(
                current['samples_mm'], [initial['samples_mm'][:3], initial['samples_mm'][6:]]) != 1:
            raise ValueError(name+' 重开后引导线方向改变')


def source_trim_length(raw_length, length, extension, low, high):
    # 分割点依附原曲线，外推只增加跨面端的保留长度。
    if extension and (low if extension['boundary_end']==0 else 1-high) != 0:
        raise ValueError('原曲线分割后未保留外推端')
    return raw_length*(high-low) + (length-raw_length if extension else 0.)


def measure(doc, parameters):
    """读回实际长度、端点及比例；技术容差0.001mm不代表工程/DS许可范围。"""
    validate(parameters)
    part = doc.Part
    support = part.HybridBodies.Item(CONTAINER)
    shapes = support.HybridShapes
    spa = doc.GetWorkbench('SPAWorkbench')
    result = {'guides': {}, 'up_to_date': 1}
    for name, spec in parameters['guides'].items():
        source_name = 'continuous' if shared_contour(parameters['guides']) else name
        raw = shapes.Item(source_name+'_Extract')
        _, tips = chain_geometry(spec['edges'])
        base, inverted = _oriented(doc, support, source_name, raw, tips)
        curve = shapes.Item(name+'_Extended') if spec['extension'] else base
        final = shapes.Item(name+'_Trimmed')
        measured = spa.GetMeasurable(part.CreateReferenceFromObject(final))
        untrimmed = spa.GetMeasurable(part.CreateReferenceFromObject(curve))
        length = float(untrimmed.Length)
        samples = _values(untrimmed, 'GetPointsOnCurve', 9)
        points = {0.: samples[:3], 1.: samples[6:]}
        if spec['extension']:
            fixed = 1 - spec['extension']['boundary_end']
            if math.dist(points[fixed], tips[fixed]) > .001:
                raise ValueError(name+' 外推改变了应保留的另一端')
        if raw.GetNbConstraints() != len(spec['edges']) or final.GetNbCuttingElem() != len(spec['cuts']):
            raise ValueError(name+' 源边约束数或裁剪点数与请求不符')
        raw_length = float(spa.GetMeasurable(part.CreateReferenceFromObject(raw)).Length)
        if not all(math.isfinite(v) and v > 0 for v in (raw_length, length, measured.Length)):
            raise ValueError(name+' 引导线长度无效')
        if abs(raw_length-sum(edge['length_mm'] for edge in spec['edges'])) > .001:
            raise ValueError('Extracted curve length differs from the actual bounded input edges')
        cuts = []
        for index, cut in enumerate(spec['cuts'], 1):
            point = shapes.Item(name+'_Cut'+str(index))
            if point.Orientation != (-1 if cut['reverse'] else 1):
                raise ValueError('Native guide point direction differs from its declaration')
            if not math.isfinite(point.Ratio.Value) or abs(point.Ratio.Value-cut['ratio']) > 1e-9:
                raise ValueError('Native guide point ratio differs from requested parameter')
            cuts.append({**cut, 'ratio': point.Ratio.Value})
            position = 1-point.Ratio.Value if cut['reverse'] else point.Ratio.Value
            points[position] = _values(spa.GetMeasurable(part.CreateReferenceFromObject(point)), 'GetPoint', 3)
        low, high = _interval(cuts)
        final_samples = _values(measured, 'GetPointsOnCurve', 9)
        if _orientation(final_samples, [points[low], points[high]]) != 1:
            raise ValueError(name+' 裁剪段方向与保留区间不一致')
        trimmed = float(measured.Length)
        source_trim = parameters.get('trim_on_source',False)
        expected = length*(high-low)
        if source_trim:
            expected = source_trim_length(raw_length, length, spec['extension'], low, high)
        if abs(trimmed-expected) > .001:
            raise ValueError('Trimmed length differs from declared retained interval')
        if spec['extension'] is not None:
            extension = float(curve.GetLength(1).Value)
            if not math.isfinite(extension) or abs(extension-spec['extension']['length_mm']) > 1e-6:
                raise ValueError('Native curve extension differs from requested parameter')
            if abs(length-raw_length-extension) > .001:
                raise ValueError('Assembled curve extension has inconsistent length')
        result['guides'][name] = {'raw_length_mm': raw_length, 'extended_length_mm': length,
            'trimmed_length_mm': trimmed, 'samples_mm': final_samples,
            'inverted': inverted, 'source_endpoints_mm': tips, 'trim_endpoints_mm': [points[low], points[high]],
            'trim_reference': 'source' if source_trim else 'extended',
            'cut_ratios': [c['ratio'] for c in cuts], 'retained_interval': [low, high],
            'constraint_count': raw.GetNbConstraints(), 'cutting_elements': final.GetNbCuttingElem()}
        result['up_to_date'] &= int(part.IsUpToDate(final))
    return result
