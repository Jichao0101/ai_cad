"""轮圈引导选边的空间连续性。只排列显式选择的边，保留原始采样及方向。"""
import math

# 面板、输入快照和实际拓扑绑定共用的位置与长度精度，单位 mm。
TOLERANCE = 1e-5


def same_samples(a, b):
    """反向采样仍是同一条边。带符号的截交角色另行核对走向。"""
    if len(a) != 9 or len(b) != 9:
        return False
    return any(all(math.dist(a[i:i+3], b[j:j+3]) <= TOLERANCE
                   for i, j in zip((0, 3, 6), order))
               for order in ((0, 3, 6), (6, 3, 0)))


def matching_edges(selector, candidates):
    return [i for i, edge in enumerate(candidates)
            if abs(edge['length_mm'] - selector['length_mm']) <= TOLERANCE
            and same_samples(selector['samples_mm'], edge['samples_mm'])]


def match_edge(selector, candidates):
    matches = matching_edges(selector, candidates)
    if len(matches) != 1:
        raise ValueError('Expected one actual A-surface edge; found ' + str(len(matches)))
    return matches[0]


def ends(edge):
    points = edge['samples_mm']
    return points[:3], points[6:]


def spoke_anchor_points(edges, selectors):
    """返回两个约束点，按约束顺序保留各自的源边和端点方向。"""
    if (len(edges) != 2 or not isinstance(selectors, list) or len(selectors) != 2
            or any(not isinstance(s, dict) or set(s) != {'edge', 'endpoint'}
                   or any(type(v) is not int or v not in (0, 1) for v in s.values())
                   for s in selectors)
            or selectors[0]['edge'] == selectors[1]['edge']):
        raise ValueError('Two distinct edge endpoint selections required, one per source edge')
    points = [ends(edges[s['edge']])[s['endpoint']] for s in selectors]
    if math.dist(*points) <= TOLERANCE:
        raise ValueError('所选的两个约束端点重合，请改选其中一条边的另一端或重新选边。')
    return points


def ordered_chain(edges):
    """登记的左半轮圈由上至下。仅接受开放、无分支的单链。"""
    if len(edges) <= 1:
        return list(edges)
    return chain_geometry(edges)[0]


def chain_geometry(edges):
    """返回从高到低排列的源边及两个自由端，源边自身可以反向。"""
    if not edges:
        raise ValueError('引导边不能为空')
    links = {}
    points = [point for edge in edges for point in ends(edge)]
    for i, point in enumerate(points):
        for j in range(i):
            if math.dist(point, points[j]) > TOLERANCE:
                continue
            if i in links or j in links or i // 2 == j // 2:
                raise ValueError('引导边存在分叉或重合端点，请核对选区')
            links[i], links[j] = j, i
    free = [i for i in range(len(points)) if i not in links]
    if len(free) != 2:
        raise ValueError('引导边需要首尾相接，请检查断开或闭合的边')
    if abs(points[free[0]][2] - points[free[1]][2]) <= TOLERANCE:
        raise ValueError('引导链两端等高，无法确认上下方向')
    current = max(free, key=lambda i: points[i][2])
    tips = sorted((points[i] for i in free), key=lambda p: -p[2])
    result = []
    while current is not None:
        result.append(edges[current // 2])
        current = links.get(current ^ 1)
    if len(result) != len(edges):
        raise ValueError('引导选区包含独立闭环，请重新选择')
    return result, tips


def shared_contour(guides):
    """编译后的三个工位引用同一组有向源边。"""
    return (set(guides) == {'twelve','nine','six'} and
            guides['twelve']['edges'] == guides['nine']['edges'] == guides['six']['edges'])


def clock_chains(groups):
    """当前左半轮圈按全局 Z 从上至下选取，组内可以有任意多段。"""
    ordered = {}
    previous = None
    for key, label in (('twelve', '12 点'), ('nine', '9 点'), ('six', '6 点')):
        edges = groups[key]
        try:
            chain, (upper, lower) = chain_geometry(edges)
        except ValueError as exc:
            raise ValueError(f'{label}引导选区：{exc}') from exc
        if previous is not None:
            prior_label, bottom = previous
            if upper[2] > bottom[2] + TOLERANCE:
                raise ValueError(f'{prior_label}与{label}引导选区上下颠倒或重叠，请按全局 Z 从高到低分组。')
        ordered[key] = chain
        previous = label, lower
    return ordered


def adjacent_indices(candidates, selected):
    """仅提示接在当前选区自由端的候选，不替用户处理多解。"""
    tips = [p for i in selected for p in ends(candidates[i])]
    free = [p for p in tips if sum(math.dist(p, q) <= TOLERANCE for q in tips) == 1]
    return [i for i, edge in enumerate(candidates) if i not in selected and
            any(math.dist(p, q) <= TOLERANCE for p in ends(edge) for q in free)]
