"""当前输入边候选的确认窗口；只返回选择，不拥有任务或CAD状态。"""
import copy
import math


def outline_order(candidates, axes=(1, 2)):
    """按采样点到投影凸包的距离排序，保留全部边供确认；不判定真实轮廓。"""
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
    hull = half(points) + half(points[::-1])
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


def choose(parent, candidates):
    """以三个采样点的投影辅助辨认；取消不提交选区。"""
    import tkinter as tk
    from tkinter import ttk

    candidates = outline_order(candidates)

    dialog = tk.Toplevel(parent)
    dialog.title('确认轮圈引导线选区')
    dialog.transient(parent)
    dialog.grab_set()
    ttk.Label(dialog, text='分别选择A面最外侧轮廓中12、9、6点的边，可多选。候选按接近YZ投影外轮廓排序，全部边保留；排序不代表已识别。预览为三点采样折线，非精确CAD曲线。',
              wraplength=820, padding=10).pack(fill='x')
    projection = tk.StringVar(value='YZ')
    views = ttk.Combobox(dialog, textvariable=projection, values=['YZ', 'XZ', 'XY'], state='readonly', width=8)
    views.pack(anchor='w', padx=10)
    canvas = tk.Canvas(dialog, width=820, height=320, background='white')
    canvas.pack(fill='both', expand=True, padx=10)
    groups = ttk.Frame(dialog); groups.pack(fill='x', padx=10)
    selectors = {}
    labels = ('12点', '9点', '6点')
    colors = ('#1668bb', '#c24b17', '#218143')
    for column, (key, label) in enumerate(zip(('twelve', 'nine', 'six'), labels)):
        frame = ttk.Frame(groups); frame.grid(row=0, column=column, sticky='nsew', padx=4)
        groups.columnconfigure(column, weight=1)
        ttk.Label(frame, text=label).pack()
        box = tk.Listbox(frame, selectmode='extended', exportselection=False, height=7)
        scroll = ttk.Scrollbar(frame, command=box.yview)
        box.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y'); box.pack(fill='both', expand=True)
        for i, edge in enumerate(candidates): box.insert('end', f'边 {i+1}，长度 {edge["length_mm"]:.3f} mm')
        selectors[key] = box

    def redraw(event=None):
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
            canvas.create_line(*[v for point in coords for v in point], fill=color, width=3 if color != '#b8b8b8' else 1)
            if color != '#b8b8b8': canvas.create_text(*coords[1], text=str(i+1), fill=color, anchor='sw')

    for box in selectors.values(): box.bind('<<ListboxSelect>>', redraw)
    views.bind('<<ComboboxSelected>>', redraw); canvas.bind('<Configure>', redraw)
    note = tk.StringVar()
    ttk.Label(dialog, textvariable=note).pack(fill='x', padx=10)
    result = None

    def accept():
        nonlocal result
        if any(not box.curselection() for box in selectors.values()):
            note.set('请为三组引导线分别选择至少一条边。'); return
        result = {key: [{field: copy.deepcopy(candidates[i][field]) for field in ('length_mm', 'samples_mm')}
                        for i in box.curselection()] for key, box in selectors.items()}
        dialog.destroy()

    ttk.Button(dialog, text='确认选区', command=accept).pack(side='right', padx=10, pady=10)
    ttk.Button(dialog, text='取消', command=dialog.destroy).pack(side='right', padx=10, pady=10)
    parent.wait_window(dialog)
    return result
