"""当前输入边候选的确认窗口；只返回选择，不拥有任务或CAD状态。"""
import copy
import math

from ai_cad.guide_chain import TOLERANCE, adjacent_indices, ends, matching_edges, clock_chains, chain_geometry, spoke_anchor_points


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


def outline_order(candidates, axes=(1, 2)):
    """按采样点到投影凸包的距离排序，保留全部边供确认；不判定真实轮廓。"""
    hull = _hull(candidates, axes)
    if len(hull) < 2: return list(candidates)
    segments = list(zip(hull, hull[1:] + hull[:1]))

    def distance(point, a, b):
        dx, dy = b[0]-a[0], b[1]-a[1]
        ratio = max(0, min(1, ((point[0]-a[0])*dx+(point[1]-a[1])*dy)/(dx*dx+dy*dy)))
        return math.hypot(point[0]-a[0]-ratio*dx, point[1]-a[1]-ratio*dy)

    def score(edge):
        return max(min(distance((edge['samples_mm'][i+axes[0]], edge['samples_mm'][i+axes[1]]), a, b)
                       for a, b in segments) for i in (0, 3, 6))
    return sorted(candidates, key=score)


def guide_groups(candidates):
    """仅为当前 YZ 左半轮圈生成可审阅的候选。保留同端点的全部替代边。"""
    hull = set(_hull(candidates, (1, 2)))
    if not hull:
        return {}
    center = (min(y for y, z in hull) + max(y for y, z in hull)) / 2
    # 按空间端点归并。共用端点不代表同一几何，索引仅指向当前窗口。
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
    # 另一条同端点边的中间采样可能落在凸包内，仍须交给用户区分。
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
    """仅建议已登记截面的角色顺序。两组按不同方向使用带符号偏置。"""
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
    """在左半轮圈 YZ 平面按 9 点引导范围找横向边。返回当前窗口索引与轮圈侧端点。"""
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


def baffle_options(candidates, middle, anchor):
    """从中间段非约束端跨一条过渡边，按两段中较大的转角排序。"""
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
    return sorted(options, key=options.get, reverse=True)


def _spoke_comparison(canvas, candidates, options, selected, colors):
    """两个视图共享 Y 轴方向。缩放依据整个候选集，切换选择时保持位置。"""
    width, height = 318, 168
    canvas.delete('all')
    pool = sorted({index for group in options for index, _ in group})
    for column, (name, vertical) in enumerate((('YZ', 2), ('YX', 0))):
        origin = column * width
        canvas.create_text(origin+10, 12, anchor='w', text=name, fill='#475569')
        points = {i: [(candidates[i]['samples_mm'][j+1], candidates[i]['samples_mm'][j+vertical])
                      for j in (0,3,6)] for i in pool}
        xs, ys = zip(*(point for line in points.values() for point in line))
        mid_x, mid_y = (min(xs)+max(xs))/2, (min(ys)+max(ys))/2
        scale = min((width-36)/max(max(xs)-min(xs), 1e-6),
                    (height-40)/max(max(ys)-min(ys), 1e-6))
        coords = {i: [(origin+width/2+(x-mid_x)*scale, height/2+8-(y-mid_y)*scale)
                      for x,y in line] for i,line in points.items()}
        for line in coords.values():
            canvas.create_line(*line, fill='#d4dae2')
        for slot, pair in enumerate(selected):
            if pair is None:
                continue
            index, endpoint = pair
            line = coords[index]
            canvas.create_line(*line, width=3, fill=colors[slot], tags='preview-edge')
            x, y = line[endpoint*2]
            canvas.create_oval(x-4,y-4,x+4,y+4,fill=colors[slot],outline='white', tags='preview-tip')


def choose(parent, candidates, *, spoke_boundaries=False, sections=False, guides=None, review=None):
    """以三个采样点的投影辅助辨认；取消不提交选区。"""
    import tkinter as tk
    from tkinter import ttk

    if sections and spoke_boundaries:
        raise ValueError('Choose one selection purpose')
    candidates = list(candidates) if sections else outline_order(candidates)

    dialog = tk.Toplevel(parent)
    dialog.title('确认12点与6点截交曲线' if sections else '确认辐条切除边界' if spoke_boundaries else '确认轮圈引导线选区')
    dialog.transient(parent)
    dialog.grab_set()
    instruction = ('分别选择中间段、辐板段的两条A面边及其间距约束端点。每栏只选一条边；彩色圆点表示所选端点。'
                   if spoke_boundaries else '分段轮廓请分别选三栏。连续半圈只在9点栏选择完整边链，点击“使用连续半圈”。')
    explanation = '候选按接近YZ投影外轮廓排序，全部边保留；排序不代表已识别。'
    if sections:
        instruction = '请选择12点、6点截面各五条源曲线，编号对应登记截面构造的曲线顺序。每栏选一条，十条曲线不能重复。'
        explanation = '候选来自当前A面与本次关联对称面的实际求交。'
    ttk.Label(dialog, text=instruction+explanation+'预览为三点采样折线。点击图中线段定位列表，重复点击切换重叠候选，再在对应栏选择。',
              wraplength=820, padding=10).pack(fill='x')
    projection = tk.StringVar(value='XZ' if sections else 'YZ')
    views = ttk.Combobox(dialog, textvariable=projection, values=['YZ', 'XZ', 'XY'], state='readonly', width=8)
    views.pack(anchor='w', padx=10)
    canvas = tk.Canvas(dialog, width=820, height=240 if sections else 320, background='white')
    canvas.pack(fill='both', expand=True, padx=10)
    groups = ttk.Frame(dialog); groups.pack(fill='x', padx=10)
    selectors = {}
    endpoints = {}
    keys = ('middle_0','middle_1','baffle_0','baffle_1') if spoke_boundaries else ('twelve','nine','six')
    labels = ('中间段第一边','中间段第二边','辐板段第一边','辐板段第二边') if spoke_boundaries else ('12点','9点','6点')
    if sections:
        keys = tuple(f'Section{clock}Source{i}' for clock in ('12','6') for i in range(1,6))
        labels = tuple(f'{clock}点曲线{i}' for clock in ('12','6') for i in range(1,6))
    colors = ('#1668bb', '#c24b17', '#218143', '#8b3ba8', '#926d00')*2
    for column, (key, label) in enumerate(zip(keys, labels)):
        row,col = divmod(column,5) if sections else (0,column)
        frame = ttk.Frame(groups); frame.grid(row=row, column=col, sticky='nsew', padx=4)
        groups.columnconfigure(col, weight=1)
        ttk.Label(frame, text=label).pack()
        if spoke_boundaries:
            endpoint = ttk.Combobox(frame, values=['首端','末端'], state='readonly', width=8)
            endpoint.set('选择端点'); endpoint.pack()
            endpoints[key] = endpoint
        box = tk.Listbox(frame, selectmode='browse' if spoke_boundaries or sections else 'extended',
                         exportselection=False, height=4 if sections else 7, width=16 if sections else 20)
        scroll = ttk.Scrollbar(frame, command=box.yview)
        box.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y'); box.pack(fill='both', expand=True)
        for i, edge in enumerate(candidates): box.insert('end', f'边 {i+1}，长度 {edge["length_mm"]:.3f} mm')
        selectors[key] = box

    # 屏幕定位仅控制滚动和提示，不改变角色、已选边或端点。
    line_indices = {}
    hits = ()
    position = 0

    def locate(event):
        nonlocal hits, position
        x, y = event.x, event.y
        items = canvas.find_overlapping(x-4, y-4, x+4, y+4)
        nearby = tuple(item for item in items if item in line_indices)
        canvas.delete('locator')
        if not nearby:
            hits = ()
            note.set('当前位置没有候选线段。')
            return
        position = (position+1) % len(nearby) if nearby == hits else 0
        hits = nearby
        item = hits[position]
        index = line_indices[item]
        for box in selectors.values():
            box.yview(index)
        canvas.create_line(*canvas.coords(item), fill='#763a9c', width=3, dash=(4, 3), tags='locator')
        note.set(f'定位边 {index+1}（附近候选 {position+1}/{len(hits)}），请在对应栏选择。')

    canvas.bind('<Button-1>', locate)

    def redraw(event=None):
        nonlocal hits
        if hits:
            note.set('')
        hits = ()
        line_indices.clear()
        canvas.delete('all')
        axes = {'YZ': (1, 2), 'XZ': (0, 2), 'XY': (0, 1)}[projection.get()]
        points = [[(edge['samples_mm'][i+axes[0]], edge['samples_mm'][i+axes[1]]) for i in (0, 3, 6)] for edge in candidates]
        xs = [p[0] for line in points for p in line]; ys = [p[1] for line in points for p in line]
        low_x, low_y = min(xs), min(ys)
        scale = min((max(canvas.winfo_width(), 100)-40)/max(max(xs)-low_x, 1e-6),
                    (max(canvas.winfo_height(), 100)-40)/max(max(ys)-low_y, 1e-6))
        selected = [set(box.curselection()) for box in selectors.values()]
        for i, line in enumerate(points):
            color = next((colors[j] for j, values in enumerate(selected) if i in values), '#b8b8b8')
            coords = [(20+(x-low_x)*scale, canvas.winfo_height()-20-(y-low_y)*scale) for x,y in line]
            item = canvas.create_line(*[v for point in coords for v in point], fill=color,
                                      width=3 if color != '#b8b8b8' else 1, tags='candidate')
            line_indices[item] = i
            if color != '#b8b8b8': canvas.create_text(*coords[1], text=str(i+1), fill=color, anchor='sw')
            for j, key in enumerate(keys):
                if spoke_boundaries and i in selected[j] and endpoints[key].current() >= 0:
                    x,y = coords[0 if endpoints[key].current()==0 else 2]
                    canvas.create_oval(x-4,y-4,x+4,y+4,fill=colors[j],outline=colors[j])
                    canvas.create_text(x,y,text=labels[j],anchor='nw',fill=colors[j])

    def selection_changed(event):
        redraw()
        if not sections and not spoke_boundaries:
            indices = event.widget.curselection()
            nearby = adjacent_indices(candidates, indices) if indices else []
            numbers = '、'.join(str(i+1) for i in nearby[:12])
            note.set('相邻候选边号（按 Ctrl 多选）：' + numbers + ('…' if len(nearby)>12 else '')
                     if nearby else '请选择空间相连的边。')

    for box in selectors.values(): box.bind('<<ListboxSelect>>', selection_changed)
    for combo in endpoints.values(): combo.bind('<<ComboboxSelected>>', redraw)
    views.bind('<<ComboboxSelected>>', redraw); canvas.bind('<Configure>', redraw)
    note = tk.StringVar()
    ttk.Label(dialog, textvariable=note).pack(fill='x', padx=10)
    result = None

    suggestions = {}

    def selected_state(group):
        names = {'middle': keys[:2], 'baffle': keys[2:], 'sections': keys}.get(group, (group,))
        return [(selectors[k].curselection(), endpoints[k].current() if k in endpoints else None)
                for k in names]

    def remember(group, decisions):
        suggestions[group] = (selected_state(group), decisions)

    def finish():
        # 记录用户确认时的选择与建议的关系。取消、预览、定位均不提交。
        if review is not None:
            groups = ('middle', 'baffle') if spoke_boundaries else ('sections',) if sections else keys
            for group in groups:
                method, decisions = 'manual', []
                if group in suggestions:
                    proposed, decisions = suggestions[group]
                    method = 'accepted' if proposed == selected_state(group) else 'edited'
                    if group == 'baffle' and suggested_middle != selected_state('middle'):
                        method = 'edited'
                review[group] = {'method': method, 'pool': len(candidates), 'choices': decisions}
        dialog.destroy()

    suggested_middle = None

    def accept_continuous():
        nonlocal result
        indices = selectors['nine'].curselection()
        if not indices or selectors['twelve'].curselection() or selectors['six'].curselection():
            note.set('连续半圈请只在9点栏选择从12点到6点的完整外轮廓。')
            return
        if any(matching_edges(candidates[i], candidates) != [i] for i in indices):
            note.set('选边存在重合候选，无法唯一绑定。')
            return
        try:
            chain, _ = chain_geometry([candidates[i] for i in indices])
        except ValueError as exc:
            note.set(str(exc))
            return
        result = {'continuous':[{k:copy.deepcopy(e[k]) for k in ('samples_mm','length_mm')} for e in chain]}
        if review is not None:
            for key in keys:
                review.pop(key,None)
            review['continuous'] = dict(method='manual',pool=len(candidates),choices=[])
        dialog.destroy()

    def accept():
        nonlocal result
        if any(not box.curselection() for box in selectors.values()):
            note.set('请为每栏选择所需的边。'); return
        for label, key in zip(labels, keys):
            for index in selectors[key].curselection():
                matches = matching_edges(candidates[index], candidates)
                if matches != [index]:
                    numbers = '、'.join(str(i+1) for i in matches[:5])
                    detail = f'边 {numbers} 共 {len(matches)} 项几何重合' if matches else '边的采样无效'
                    note.set(f'{label}：{detail}，无法唯一绑定，请重新选边或检查输入。')
                    return
        if sections:
            indices = [box.curselection()[0] for box in selectors.values()]
            if len(set(indices)) != 10:
                note.set('十个截面角色需要十条不同的曲线。'); return
            result = {key:{field:copy.deepcopy(candidates[index][field]) for field in ('length_mm','samples_mm')}
                      for key,index in zip(keys,indices)}
            finish(); return
        if spoke_boundaries:
            if any(combo.current()<0 for combo in endpoints.values()):
                note.set('请明确选择每条边的约束端点。'); return
            if any(selectors[group+'_0'].curselection()==selectors[group+'_1'].curselection() for group in ('middle','baffle')):
                note.set('同一切除边界的两条源边必须不同。'); return
            selected = {}
            for group in ('middle','baffle'):
                selected[group] = {'edges':[
                    {field:copy.deepcopy(candidates[selectors[group+'_'+str(i)].curselection()[0]][field])
                     for field in ('length_mm','samples_mm')} for i in range(2)],
                    'anchor_endpoints':[{'edge':i,'endpoint':endpoints[group+'_'+str(i)].current()} for i in range(2)]}
                try:
                    spoke_anchor_points(selected[group]['edges'], selected[group]['anchor_endpoints'])
                except ValueError as error:
                    note.set(('中间段' if group == 'middle' else '辐板段') + '：' + str(error))
                    return
            result = selected
            finish(); return
        try:
            chosen = clock_chains({key: [candidates[i] for i in selectors[key].curselection()]
                                   for key in keys})
        except ValueError as error:
            note.set(str(error))
            return
        result = {key: [{field: copy.deepcopy(edge[field]) for field in ('length_mm','samples_mm')}
                        for edge in chain] for key,chain in chosen.items()}
        finish()

    def suggest():
        if any(box.curselection() for box in selectors.values()):
            note.set('已保留手工选区。需要重新建议时请先清空各栏。')
            return
        if sections:
            proposed = section_roles(candidates, guides)
            if not proposed:
                note.set('截交闭环、方向或引导端点与已知结构不一致，请手动选择十条曲线。')
                return
            for key, index in proposed.items():
                selectors[key].selection_set(index)
                selectors[key].see(index)
            redraw()
            remember('sections', [])
            note.set('已按引导端点和截交闭环填入建议。请核对十个投影角色后确认。')
            return
        groups = guide_groups(candidates)
        if not groups:
            note.set('无法从当前投影分出三条独立引导链，请手动选边。')
            return
        indices = {key: [] for key in keys}
        choices = {key: [] for key in keys}
        for key, label in zip(keys, labels):
            for alternatives in groups[key]:
                if len(alternatives) == 1:
                    indices[key].append(alternatives[0])
                    continue
                prompt = tk.Toplevel(dialog)
                prompt.title(label + '引导边有多个候选')
                prompt.transient(dialog)
                prompt.grab_set()
                ttk.Label(prompt, text='这些边的空间端点相同。请核对中间采样点和长度（mm），或取消后手动选边。',
                          padding=12).pack()
                choice = tk.IntVar(value=-1)
                for index in alternatives:
                    edge = candidates[index]
                    xyz = ', '.join(f'{v:.6f}' for v in edge['samples_mm'][3:6])
                    text = f"边 {index+1}    XYZ ({xyz})    长度 {edge['length_mm']:.6f}"
                    ttk.Radiobutton(prompt, text=text, variable=choice, value=index).pack(anchor='w', padx=12)
                confirmed = []
                def use():
                    if choice.get() in alternatives:
                        confirmed.append(choice.get())
                        prompt.destroy()
                ttk.Button(prompt, text='使用此边', command=use).pack(side='right', padx=12, pady=12)
                ttk.Button(prompt, text='取消', command=prompt.destroy).pack(side='right')
                dialog.wait_window(prompt)
                if not dialog.winfo_exists():
                    return
                dialog.grab_set()
                if not confirmed:
                    note.set('已取消分组，选区保持为空。')
                    return
                indices[key].append(confirmed[0])
                choices[key].append([alternatives.index(confirmed[0])+1, len(alternatives)])
        for key, box in selectors.items():
            for index in indices[key]:
                box.selection_set(index)
            box.see(indices[key][0])
            remember(key, choices[key])
        redraw()
        note.set('已填入左半轮圈投影建议，请核对三栏和预览，可手动调整后确认。')

    def suggest_spoke(group):
        is_middle = group == 'middle'
        label = '中间段' if is_middle else '辐板段'
        if is_middle:
            options = middle_options(candidates, guides)
            description = '9 点引导线范围内按 Y 跨度降序排列。第一栏在上，第二栏在下，约束端取靠左侧轮圈的一端。'
        else:
            pairs = []
            for i in range(2):
                key = f'middle_{i}'
                indices = selectors[key].curselection()
                anchor = endpoints[key].current()
                if not indices or anchor < 0:
                    note.set('请先指定中间段两条边和各自的约束端点。')
                    return
                pairs.append((indices[0], anchor))
            if pairs[0][0] == pairs[1][0]:
                note.set('中间段需要两条不同的边。')
                return
            options = [baffle_options(candidates, index, end) for index, end in pairs]
            description = '从中间段另一端跨一条过渡边，按采样方向变化从小到大排列。请选择两条边及其连接端。'
        if not all(options):
            note.set(f'当前几何未找到两组{label}候选，请手动选边。')
            return
        prompt = tk.Toplevel(dialog)
        prompt.title(f'核对{label}候选')
        prompt.transient(dialog)
        prompt.grab_set()
        info = tk.StringVar(value=description)
        ttk.Label(prompt, textvariable=info, padding=12).pack()
        palette = colors[:2] if is_middle else colors[2:4]
        preview_canvas = tk.Canvas(prompt, width=636, height=168, background='white', highlightthickness=0)
        preview_canvas.pack(padx=12)
        ttk.Label(prompt, text='灰线为两栏候选的三点投影，圆点为约束端。填入预览后替换该组，取消保留原选择。').pack()
        menus = []
        def compare(event=None):
            selected = [choices[m.current()] if m.current() >= 0 else None
                        for m,choices in zip(menus, options)]
            _spoke_comparison(preview_canvas, candidates, options, selected, palette)

        for i, alternatives in enumerate(options):
            values = []
            for index, endpoint in alternatives:
                edge = candidates[index]
                xyz = ', '.join(f'{v:.4f}' for v in ends(edge)[endpoint])
                side = '首端' if endpoint == 0 else '末端'
                values.append(f"边 {index+1}    {side} XYZ ({xyz})    长度 {edge['length_mm']:.4f} mm")
            ttk.Label(prompt, text=labels[i if is_middle else i+2], foreground=palette[i]).pack(anchor='w', padx=12)
            menu = ttk.Combobox(prompt, values=values, state='readonly', width=76)
            menu.pack(padx=12, pady=6)
            key = f'{group}_{i}'
            current = selectors[key].curselection()
            if current:
                pair = (current[0], endpoints[key].current())
                if pair in alternatives:
                    menu.current(alternatives.index(pair))
            menu.bind('<<ComboboxSelected>>', compare)
            menus.append(menu)
        compare()

        def preview():
            nonlocal suggested_middle
            if any(menu.current() < 0 for menu in menus):
                info.set('请逐栏选择，或取消后手动指定。')
                return
            chosen = [group[menu.current()] for group,menu in zip(options,menus)]
            if chosen[0][0] == chosen[1][0]:
                info.set(f'两条{label}边不能相同。')
                return
            for i, (index, endpoint) in enumerate(chosen):
                key = f'{group}_{i}'
                selectors[key].selection_clear(0, 'end')
                selectors[key].selection_set(index)
                selectors[key].see(index)
                endpoints[key].current(endpoint)
            if not is_middle:
                suggested_middle = selected_state('middle')
            remember(group, [[menu.current()+1, len(group)] for menu,group in zip(menus,options)])
            prompt.destroy()
            redraw()
            note.set(f'请核对两条{label}边和彩色端点。可手动调整后确认。')

        ttk.Button(prompt, text='填入预览', command=preview).pack(side='right', padx=12, pady=10)
        ttk.Button(prompt, text='取消', command=prompt.destroy).pack(side='right')
        dialog.wait_window(prompt)
        if dialog.winfo_exists():
            dialog.grab_set()

    if spoke_boundaries:
        if guides:
            ttk.Button(dialog, text='查看中间段候选', command=lambda: suggest_spoke('middle')).pack(side='left', padx=10, pady=10)
        ttk.Button(dialog, text='查看辐板段候选', command=lambda: suggest_spoke('baffle')).pack(side='left', padx=10, pady=10)
    elif not sections or guides:
        ttk.Button(dialog, text='建议截交角色' if sections else '建议分组', command=suggest).pack(side='left', padx=10, pady=10)

    if not sections and not spoke_boundaries:
        ttk.Button(dialog, text='使用连续半圈', command=accept_continuous).pack(side='left', padx=10)
    ttk.Button(dialog, text='确认选区', command=accept).pack(side='right', padx=10, pady=10)
    ttk.Button(dialog, text='取消', command=dialog.destroy).pack(side='right', padx=10, pady=10)
    parent.wait_window(dialog)
    return result
