"""从本次 A 面和对称截交的几何目录求解选区。索引只在本次计算内有效。"""
import copy
import math

from ai_cad.domain.steering_wheel.guide_chain import TOLERANCE, ends, matching_edges, clock_chains, chain_geometry, spoke_anchor_points


def _hull(candidates, axes):
    points = sorted(set((e['samples_mm'][i+axes[0]], e['samples_mm'][i+axes[1]])
                        for e in candidates for i in (0, 3, 6)))
    def half(sequence):
        hull = []
        for point in sequence:
            while len(hull) > 1:
                a, b = hull[-2:]
                turn = (b[0]-a[0])*(point[1]-a[1]) - (b[1]-a[1])*(point[0]-a[0])
                if turn > 0: break
                hull.pop()
            hull.append(point)
        return hull[:-1]
    return half(points) + half(points[::-1])


def guide_groups(candidates):
    """仅为当前 YZ 左半轮圈生成可审阅的候选。保留同端点的全部替代边。"""
    hull = set(_hull(candidates, (1, 2)))
    if not hull:
        return {}
    center = (min(y for y, z in hull) + max(y for y, z in hull)) / 2
    # 按空间端点归并。共用端点不代表同一几何，索引仅指向当前目录。
    vertices = []
    bundles = {}
    for i, edge in enumerate(candidates):
        p = edge['samples_mm']
        if p[4] >= center or tuple(p[4:6]) not in hull:
            continue
        pair = []
        for point in ends(edge):
            matches = [j for j, v in enumerate(vertices) if math.dist(point, v) <= TOLERANCE]
            if len(matches) > 1:
                return {}
            if not matches:
                vertices.append(point)
            pair.append(matches[0] if matches else len(vertices)-1)
        if pair[0] == pair[1]:
            return {}
        bundles.setdefault(tuple(sorted(pair)), []).append(i)
    # 另一条同端点边的中间采样可能落在凸包内，仍须比较轴向连续性。
    included = {i for group in bundles.values() for i in group}
    for i, edge in enumerate(candidates):
        if i in included:
            continue
        pair = []
        for point in ends(edge):
            matches = [j for j, v in enumerate(vertices) if math.dist(point, v) <= TOLERANCE]
            if len(matches) != 1:
                break
            pair.append(matches[0])
        key = tuple(sorted(pair))
        if key in bundles:
            bundles[key].append(i)
    neighbors = [[] for _ in vertices]
    for a, b in bundles:
        neighbors[a].append(b)
        neighbors[b].append(a)
    tips = [i for i, links in enumerate(neighbors) if len(links) == 1]
    if len(tips) != 6 or any(len(links) > 2 for links in neighbors):
        return {}
    chains = []
    seen = set()
    for start in tips:
        if start in seen:
            continue
        previous, current = None, start
        chain = []
        while True:
            seen.add(current)
            onward = [v for v in neighbors[current] if v != previous]
            if not onward:
                break
            nxt = onward[0]
            chain.append(bundles[tuple(sorted((current, nxt)))])
            previous, current = current, nxt
        top, bottom = vertices[start][2], vertices[current][2]
        if abs(top-bottom) <= TOLERANCE:
            return {}
        if top < bottom:
            chain.reverse()
        chains.append((max(top,bottom), min(top,bottom), chain))
    if len(seen) != len(vertices):
        return {}
    chains.sort(key=lambda c: c[0], reverse=True)
    if any(upper[1] <= lower[0] + TOLERANCE for upper, lower in zip(chains, chains[1:])):
        return {}
    return {key: c[2] for key,c in zip(('twelve','nine','six'), chains)}


def section_roles(candidates, guides):
    """识别已登记截面的角色顺序。两组按不同方向使用带符号偏置。"""
    def incident(point):
        return [(i, side) for i, curve in enumerate(candidates)
                for side, tip in enumerate(ends(curve))
                if math.dist(point, tip) <= TOLERANCE]

    selected = {}
    free_ends = {}
    if 'continuous' in guides:
        if set(guides)!={'continuous'}:
            return {}
        try:
            _, tips = chain_geometry(guides['continuous'])
        except ValueError:
            return {}
        free_ends = dict(zip(('twelve','six'), tips))
    # 从轮圈外缘沿 +X 侧绕行；索引是环内位置，与 CATIA 枚举编号无关。
    # 12 点跳过一条过渡边，6 点跳过两条，保留登记草图的投影顺序。
    for clock, key, count, side, slots in (
        ('12', 'twelve', 6, 0, (3, 0, 5, 4, 2)),
        ('6', 'six', 7, 1, (0, 6, 5, 4, 2)),
    ):
        tips = ([free_ends[key]] if free_ends else
                [tip for edge in guides.get(key, []) for tip in ends(edge)])
        # 引导端点与求交顶点来自不同构造。仅候选定位沿用引导端读回的
        # 0.001 mm 技术精度，XZ 投影、截线接合与有向曲线身份仍按原精度。
        nearby = [(n, index, end) for n,tip in enumerate(tips)
                  for index, curve in enumerate(candidates) for end, vertex in enumerate(ends(curve))
                  if math.dist(tip, vertex) <= .001]
        if len(nearby) != 2:
            return {}
        (n, i, a), (other, j, b) = nearby
        anchor = tips[n]
        vertex = ends(candidates[i])[a]
        if (n != other or i == j
                or any(math.hypot(anchor[0]-p[0], anchor[2]-p[2]) > TOLERANCE
                       for p in (vertex, ends(candidates[j])[b]))):
            return {}
        anchor = vertex
        at_anchor = incident(anchor)
        if set(at_anchor) != {(i,a), (j,b)}:
            return {}
        # 两侧必须夹住引导端点，避免由枚举顺序决定绕行方向。
        deltas = [ends(candidates[i])[1-end][0]-anchor[0] for i, end in at_anchor]
        if min(deltas) >= -TOLERANCE or max(deltas) <= TOLERANCE:
            return {}
        start = at_anchor[deltas.index(max(deltas))]
        current = start
        chain = []
        for _ in range(count):
            index, entry = current
            # 12 点由本件极值定位参考端点并试算偏置方向。6 点仍使用指定的有向偏置。
            if (clock=='6' and entry != side) or index in chain:
                return {}
            chain.append(index)
            exit_point = ends(candidates[index])[1-entry]
            adjacent = incident(exit_point)
            if len(adjacent) != 2:
                return {}
            adjacent.remove((index, 1-entry))
            current = adjacent[0]
        if current != start or math.dist(exit_point, anchor) > TOLERANCE:
            return {}
        for number, slot in enumerate(slots, 1):
            selected[f'Section{clock}Source{number}'] = chain[slot]
    return selected if len(set(selected.values())) == 10 else {}


def middle_options(candidates, guides):
    """在左半轮圈 YZ 平面按 9 点引导范围找横向边。返回当前目录索引与轮圈侧端点。"""
    groups = [[], []]
    if not guides or not all(guides.get(k) for k in ('twelve', 'nine', 'six')):
        return groups
    nine = [p for e in guides['nine'] for p in ends(e)]
    outer = min(p[1] for p in nine)
    inner = min(max(p[1] for e in guides[k] for p in ends(e)) for k in ('twelve', 'six'))
    low, high = min(p[2] for p in nine), max(p[2] for p in nine)
    middle = (low + high) / 2
    if inner - outer <= TOLERANCE or high - low <= TOLERANCE:
        return groups
    for index, edge in enumerate(candidates):
        a, b = ends(edge)
        span = abs(a[1] - b[1])
        if span <= max(TOLERANCE, abs(a[2] - b[2])):
            continue
        points = (a, edge['samples_mm'][3:6], b)
        if not all(outer < p[1] < inner and low < p[2] < high for p in points):
            continue
        if all(p[2] > middle for p in points):
            group = groups[0]
        elif all(p[2] < middle for p in points):
            group = groups[1]
        else:
            continue
        group.append((span, index, 0 if a[1] < b[1] else 1))
    return [[(index, endpoint) for _, index, endpoint in sorted(g, key=lambda x: -x[0])] for g in groups]


def baffle_options(candidates, middle, anchor, *, best_only=False):
    """从中间段非约束端跨一条过渡边，保留最大转角最小的延续。"""
    def incident(point):
        for index, edge in enumerate(candidates):
            for side, tip in enumerate(ends(edge)):
                if math.dist(tip, point) <= TOLERANCE:
                    yield index, side

    def direction(a, b):
        length = math.dist(a, b)
        if length > TOLERANCE:
            return tuple((y-x)/length for x,y in zip(a,b))

    def alignment(a, b):
        return sum(x*y for x,y in zip(a,b))

    edge = candidates[middle]
    tip = ends(edge)[1-anchor]
    tangent = direction(edge['samples_mm'][3:6], tip)
    if not tangent:
        return []
    options = {}
    for link, side in incident(tip):
        if link == middle:
            continue
        end = ends(candidates[link])[1-side]
        bridge = direction(tip, end)
        if not bridge:
            continue
        for index, endpoint in incident(end):
            if index in (link, middle):
                continue
            onward = direction(end, candidates[index]['samples_mm'][3:6])
            if not onward:
                continue
            score = min(alignment(tangent, bridge), alignment(bridge, onward))
            key = (index, endpoint)
            options[key] = max(options.get(key, -1), score)
    if not best_only:
        return sorted(options, key=options.get, reverse=True)
    if not options:
        return []
    best = max(options.values())
    return [key for key, value in options.items() if best - value <= TOLERANCE]

def _geometry(edge):
    return {k: copy.deepcopy(edge[k]) for k in ('length_mm', 'samples_mm')}


def _guide(edges, bundle):
    # 同端点的外缘候选沿 X 保持在两端深度范围内，避免取到回折的邻面边。
    def compatible(i):
        x, mid, end = edges[i]['samples_mm'][::3]
        return min(x, end)-TOLERANCE <= mid <= max(x, end)+TOLERANCE
    matches = bundle if len(bundle) == 1 else [i for i in bundle if compatible(i)]
    if len(matches) != 1:
        raise ValueError('轮圈外缘存在同端点分支，无法确定唯一的引导线。')
    return _geometry(edges[matches[0]])


def _paths(edges, group, center):
    for i, a in group:
        outer, inner = ends(edges[i])[::1 if a == 0 else -1]
        options = baffle_options(edges, i, a, best_only=True)
        for j, b in options:
            start, end = ends(edges[j])[::1 if b == 0 else -1]
            if not outer[1] < inner[1] < start[1] < end[1]:
                continue
            sign = 1 if inner[2] > center else -1
            if not sign*(end[2]-center) > sign*(start[2]-center) > 0:
                continue
            yield ((i, a), (j, b), (inner[1]-outer[1], math.dist(inner, start), edges[j]['length_mm']), len(options))


def _spokes(edges, guides):
    heights = [tip[2] for edge in guides['nine'] for tip in ends(edge)]
    center = (max(heights)+min(heights))/2
    upper, lower = [list(_paths(edges, side, center)) for side in middle_options(edges, guides)]
    # 试验排序。上下共有的有效跨度，按三段长度中最不一致的一段折减。
    pairs = []
    for top in upper:
        for bottom in lower:
            if len({p[0] for path in (top, bottom) for p in path[:2]}) != 4:
                continue
            agreement = min(min(a,b)/max(a,b) for a,b in zip(top[2], bottom[2]))
            pairs.append((min(top[2][0], bottom[2][0])*agreement, top, bottom))
    pairs.sort(key=lambda item: -item[0])
    if not pairs or (len(pairs)>1 and pairs[0][0]-pairs[1][0] <= TOLERANCE):
        raise ValueError('辐条上下边界缺失或有同等匹配的组合，无法确定切除范围。')
    _, top, bottom = pairs[0]
    if top[3] != 1 or bottom[3] != 1:
        raise ValueError('通往辐板的过渡边存在多个等效方向。')
    result = {}
    for slot, key in enumerate(('middle', 'baffle')):
        picks = [top[slot], bottom[slot]]
        geometry = [_geometry(edges[i]) for i, _ in picks]
        anchors = [dict(edge=index, endpoint=a) for index, (_, a) in enumerate(picks)]
        spoke_anchor_points(geometry, anchors)
        result[key] = dict(edges=geometry, anchor_endpoints=anchors)
    return result, len(pairs)


def resolve(edges, curves=None, spokes=True):
    groups = guide_groups(edges)
    if not groups:
        raise ValueError('轮圈外缘无法分成连续且上下有序的三组引导线。当前输入的轮廓尚不支持。')
    guides = clock_chains({k: [_guide(edges, bundle) for bundle in bundles]
                           for k, bundles in groups.items()})
    review = {}
    result = dict(guide_selections=guides, selection_review=review)
    chosen = []
    for k, group in guides.items():
        chosen.extend(group)
        review[k] = dict(method='automatic', pool=len(edges), choices=[], candidates=sum(map(len, groups[k])))
    if curves is not None:
        roles = section_roles(curves, guides)
        if not roles:
            raise ValueError('轮圈截交曲线的连接、方向或闭环与支持的截面不符，无法确定截面。')
        result['section_selections'] = {k: _geometry(curves[i]) for k, i in roles.items()}
        review['sections'] = dict(method='automatic', pool=len(curves), choices=[], candidates=len(roles))
    if spokes:
        boundaries, count = _spokes(edges, guides)
        result['spoke_selections'] = boundaries
        for k, group in boundaries.items():
            chosen.extend(group['edges'])
            review[k] = dict(method='automatic', pool=len(edges), choices=[], candidates=count)
    if any(len(matching_edges(edge, edges)) != 1 for edge in chosen):
        raise ValueError('A 面存在重合边，无法唯一绑定构造对象。')
    return result
