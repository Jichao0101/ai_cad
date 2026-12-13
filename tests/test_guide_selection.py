import tkinter as tk
import unittest
from clients.guide_selection import choose, outline_order


class ChainTests(unittest.TestCase):
    def test_middle_options_use_current_guides_and_preserve_reversed_competitors(self):
        from clients.guide_selection import middle_options
        def edge(y1,z1,y2,z2):
            return {'samples_mm':[1,y1,z1,1,(y1+y2)/2,(z1+z2)/2,1,y2,z2]}
        guides = {'twelve':[edge(30,14,40,16)], 'nine':[edge(25,14,25,4)], 'six':[edge(30,4,40,2)]}
        edges = [edge(28,11,34,11), edge(36,12,27,12), edge(27,12,36,12),
                 edge(36,8,29,8), edge(28,9,34,12), edge(27,15,31,15), edge(28,5,29,8)]
        self.assertEqual(middle_options(edges, guides), [[(1,1),(2,0),(0,0)],[(3,1)]])
        self.assertEqual(middle_options(edges, {}), [[],[]])
        self.assertEqual(middle_options(edges, dict(guides,nine=[edge(25,9,25,9)])), [[],[]])
        edges[0]['samples_mm'][5] = 7
        self.assertNotIn((0,0), middle_options(edges, guides)[0])

    def test_chain_is_spatial_not_display_order(self):
        from ai_cad.guide_chain import adjacent_indices, ordered_chain

        def edge(a, b, x=0):
            return {'length_mm':abs(b-a), 'samples_mm':[x,0,a,x,0,(a+b)/2,x,0,b]}
        top, mid, low = edge(4,3), edge(1,3), edge(1,0)
        options = [low, top, mid, edge(3,2,1), edge(3,5)]
        self.assertEqual(adjacent_indices(options, [1]), [2,4])
        self.assertEqual(ordered_chain(options[:3]), [top,mid,low])
        self.assertEqual(mid['samples_mm'][2],1)
        for invalid in ([low,top], [top,mid,options[-1]], [low,edge(0,1)], [top,options[3]]):
            with self.assertRaises(ValueError):
                ordered_chain(invalid)


class GuideSelectionTests(unittest.TestCase):
    def test_outline_ranking_preserves_inner_edges_and_does_not_mutate_input(self):
        def edge(name, points):
            return {'candidate_id': name, 'length_mm': 1, 'samples_mm': [v for y,z in points for v in (0,y,z)]}
        inner = edge('inner', [(0,0), (0.2,0), (0.4,0)])
        top = edge('top', [(-1,1), (0,1), (1,1)])
        bottom = edge('bottom', [(-1,-1), (0,-1), (1,-1)])
        candidates = [inner, top, bottom]
        ranked = outline_order(candidates)
        self.assertEqual([e['candidate_id'] for e in ranked], ['top','bottom','inner'])
        self.assertIs(candidates[0], inner)
        self.assertEqual(outline_order([]), [])
        self.assertEqual(outline_order([inner], (0, 2)), [inner])

    def setUp(self):
        self.root = tk.Tk(); self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.edges = [{'candidate_id': str(i), 'length_mm': 10+i,
                       'samples_mm': [i, 0, 0, i, 5, 0, i, 10, 0]} for i in range(3)]

    def widgets(self):
        found = []
        def visit(widget):
            for child in widget.winfo_children():
                found.append(child); visit(child)
        visit(self.root)
        return found

    def test_suggest_from_empty_preserves_ambiguity_until_explicit_choice(self):
        import math
        from clients.guide_selection import guide_groups
        def arc(a, b, depth=0):
            points = [v for angle in (a, (a+b)/2, b)
                      for v in (depth if angle == (a+b)/2 else 0,
                                -math.sin(math.radians(angle)), math.cos(math.radians(angle)))]
            return {'samples_mm':points, 'length_mm':float(b-a)}
        edges = [arc(0,20),arc(20,40),arc(20,40,1),arc(60,120),arc(140,180),arc(250,290)]
        self.assertEqual(guide_groups(edges),{'twelve':[[0],[1,2]],'nine':[[3]],'six':[[4]]})
        inside = arc(20,40,2)
        inside['samples_mm'][4] *= .9
        self.assertEqual(guide_groups(edges+[inside])['twelve'][1], [1,2,6])
        self.assertFalse(guide_groups(edges[3:]))
        self.assertFalse(guide_groups(edges+[arc(20,30)]))
        observed = []
        def button(parent, name):
            return next(w for w in parent.winfo_children()
                        if w.winfo_class() == 'TButton' and w.cget('text') == name)
        def resolve(dialog, cancel):
            prompt = next(w for w in dialog.winfo_children() if isinstance(w, tk.Toplevel))
            try:
                button(prompt,'使用此边').invoke()
                observed.append(bool(prompt.winfo_exists()))
                if not cancel:
                    next(w for w in prompt.winfo_children() if w.winfo_class() == 'TRadiobutton'
                         and 'XYZ (1.000000' in w.cget('text')).invoke()
                    button(prompt,'使用此边').invoke()
            finally:
                if prompt.winfo_exists():
                    prompt.destroy()
        def exercise():
            dialog = next(w for w in self.widgets() if isinstance(w, tk.Toplevel))
            try:
                boxes = [w for w in self.widgets() if isinstance(w, tk.Listbox)]
                self.root.after(20,resolve,dialog,True)
                button(dialog,'建议分组').invoke()
                observed.append([box.curselection() for box in boxes])
                self.root.after(20,resolve,dialog,False)
                button(dialog,'建议分组').invoke()
                button(dialog,'建议分组').invoke()
                button(dialog,'确认选区').invoke()
            finally:
                if dialog.winfo_exists():
                    dialog.destroy()
        self.root.after(50,exercise)
        review = {}
        result = choose(self.root,edges,review=review)
        self.assertEqual(review['twelve']['method'],'accepted')
        self.assertEqual(review['twelve']['choices'][0][1],2)
        self.assertEqual(observed,[True,[(),(),()],True])
        self.assertEqual(result,{'twelve':[edges[0],edges[2]],'nine':[edges[3]],'six':[edges[4]]})

    def test_projection_cycles_overlaps_without_changing_roles(self):
        self.root.attributes('-alpha', 0)
        self.root.deiconify()
        self.root.update()
        import time
        observed = []
        deadline = time.monotonic()+5
        def locate():
            widgets = self.widgets()
            canvas = next(w for w in widgets if isinstance(w, tk.Canvas))
            boxes = [w for w in widgets if isinstance(w, tk.Listbox)]
            # 等待 Configure 实际绘制。机器负载高时固定延时可能早于首次布局。
            lines = canvas.find_withtag('candidate')
            if not lines and time.monotonic()<deadline:
                self.root.after(20, locate)
                return
            try:
                if not lines:
                    observed.append('候选画布未在五秒内完成绘制')
                    return
                boxes[0].selection_set(2)
                line = lines[0]
                x, y = canvas.coords(line)[2:4]
                for _ in range(4):
                    canvas.event_generate('<Button-1>', x=int(x), y=int(y))
                    text = next(w.cget('text') for w in widgets
                                if w.winfo_class() == 'TLabel' and '定位边' in w.cget('text'))
                    observed.append((text.split('（')[0], [b.curselection() for b in boxes]))
                canvas.event_generate('<Button-1>', x=1, y=1)
                observed.append(canvas.find_withtag('locator'))
            finally:
                next(w for w in widgets if w.winfo_class() == 'TButton' and w.cget('text') == '取消').invoke()
        self.root.after_idle(locate)
        self.assertIsNone(choose(self.root, self.edges))
        self.assertEqual(observed, [(f'定位边 {n}', [(2,), (), ()]) for n in (1,2,3,1)] + [()])

    def test_coincident_candidates_keep_dialog_and_other_roles_for_reselection(self):
        from unittest.mock import patch
        self.edges = self.clock_edges()
        duplicate = {'length_mm':10.000001,'samples_mm':[0,0,0,0,0,5.000001,0,0,10]}
        edges = self.edges + [duplicate,{'length_mm':14,'samples_mm':[4,0,14,4,0,7,4,0,0]}]
        retained = []
        def select():
            boxes = [w for w in self.widgets() if isinstance(w, tk.Listbox)]
            buttons = {w.cget('text'):w for w in self.widgets() if w.winfo_class()=='TButton'}
            for i,box in enumerate(boxes):
                box.selection_set(i)
            buttons['确认选区'].invoke()
            if boxes[0].winfo_exists():
                retained.extend(box.curselection() for box in boxes)
                boxes[0].selection_clear(0,tk.END)
                boxes[0].selection_set(4)
                buttons['确认选区'].invoke()
                if boxes[0].winfo_exists():
                    buttons['取消'].invoke()
        self.root.after(50, select)
        with patch('clients.guide_selection.outline_order',return_value=edges):
            result = choose(self.root, edges)
        self.assertEqual(retained, [(0,),(1,),(2,)])
        self.assertEqual(result['twelve'][0]['length_mm'],14)

    def clock_edges(self):
        return [{'length_mm':10, 'samples_mm':[i,0,10-20*i,i,0,5-20*i,i,0,-20*i]}
                for i in range(3)]

    def test_real_tk_confirm_returns_geometry_not_display_ids(self):
        self.edges = self.clock_edges()
        retained = []
        def accept():
            boxes = [w for w in self.widgets() if isinstance(w, tk.Listbox)]
            buttons = {w.cget('text'): w for w in self.widgets() if w.winfo_class() == 'TButton'}
            ordered = outline_order(self.edges)
            for indices in ((2,1,0), (0,1,2)):
                for i, box in zip(indices,boxes):
                    box.selection_clear(0,tk.END)
                    box.selection_set(ordered.index(self.edges[i]))
                    box.event_generate('<<ListboxSelect>>')
                buttons['确认选区'].invoke()
                if not boxes[0].winfo_exists():
                    return
                retained.append([box.curselection() for box in boxes])
            buttons['取消'].invoke()
        self.root.after(50, accept)
        result = choose(self.root, self.edges)
        self.assertEqual(len(retained), 1)
        self.assertTrue(all(retained[0]))
        self.assertEqual(list(result), ['twelve', 'nine', 'six'])
        for i, edges in enumerate(result.values()):
            self.assertEqual(edges, [{k: self.edges[i][k] for k in ('length_mm', 'samples_mm')}])
        result['twelve'][0]['samples_mm'][0] = 99
        self.assertEqual(self.edges[0]['samples_mm'][0], 0)

    def test_empty_confirmation_keeps_dialog_and_cancel_returns_no_selection(self):
        def cancel():
            buttons = {w.cget('text'): w for w in self.widgets() if w.winfo_class() == 'TButton'}
            buttons['确认选区'].invoke()
            self.assertTrue(buttons['取消'].winfo_exists())
            buttons['取消'].invoke()
        self.root.after(50, cancel)
        self.assertIsNone(choose(self.root, self.edges))

    def test_spoke_choices_return_ordered_edges_and_explicit_endpoints(self):
        def accept():
            boxes = [w for w in self.widgets() if isinstance(w, tk.Listbox)]
            combos = [w for w in self.widgets() if w.winfo_class()=='TCombobox' and '首端' in w.cget('values')]
            for i,box in enumerate(boxes):
                box.selection_set(i%2);box.event_generate('<<ListboxSelect>>')
            for i,combo in enumerate(combos):
                combo.current(i%2);combo.event_generate('<<ComboboxSelected>>')
            next(w for w in self.widgets() if w.winfo_class()=='TButton' and w.cget('text')=='确认选区').invoke()
        self.root.after(50,accept)
        result = choose(self.root,self.edges,spoke_boundaries=True)
        for group in ('middle','baffle'):
            self.assertEqual(result[group]['anchor_endpoints'],[{'edge':0,'endpoint':0},{'edge':1,'endpoint':1}])
            self.assertEqual(result[group]['edges'],[{k:e[k] for k in ('length_mm','samples_mm')} for e in self.edges[:2]])
        result['middle']['edges'][0]['samples_mm'][0]=99
        self.assertEqual(self.edges[0]['samples_mm'][0],0)

    def test_shared_vertex_requires_reselection_before_closing(self):
        self.edges[1]['samples_mm'][:3] = self.edges[0]['samples_mm'][:3]
        observed = []
        def accept():
            boxes = [w for w in self.widgets() if isinstance(w,tk.Listbox)]
            combos = [w for w in self.widgets() if w.winfo_class()=='TCombobox' and '首端' in w.cget('values')]
            buttons = {w.cget('text'):w for w in self.widgets() if w.winfo_class()=='TButton'}
            try:
                for i, box in enumerate(boxes):
                    box.selection_set(i%2)
                for combo in combos:
                    combo.current(0)
                for index in (1,3):
                    buttons['确认选区'].invoke()
                    observed.append(buttons['取消'].winfo_exists())
                    combos[index].current(1)
                buttons['确认选区'].invoke()
            finally:
                if buttons['取消'].winfo_exists():
                    buttons['取消'].invoke()
        self.root.after(50, accept)
        result = choose(self.root, self.edges, spoke_boundaries=True)
        self.assertEqual(observed,[True,True])
        self.assertEqual(result['baffle']['anchor_endpoints'][1]['endpoint'],1)

    def test_spoke_confirmation_requires_endpoint_and_distinct_edges(self):
        def cancel():
            boxes = [w for w in self.widgets() if isinstance(w,tk.Listbox)]
            combos = [w for w in self.widgets() if w.winfo_class()=='TCombobox' and '首端' in w.cget('values')]
            buttons = {w.cget('text'):w for w in self.widgets() if w.winfo_class()=='TButton'}
            for i,box in enumerate(boxes):box.selection_set(i%2)
            buttons['确认选区'].invoke()
            self.assertTrue(buttons['取消'].winfo_exists())
            for combo in combos:combo.current(0)
            boxes[1].selection_clear(0,'end');boxes[1].selection_set(0)
            buttons['确认选区'].invoke()
            self.assertTrue(buttons['取消'].winfo_exists())
            buttons['取消'].invoke()
        self.root.after(50,cancel)
        self.assertIsNone(choose(self.root,self.edges,spoke_boundaries=True))

    def test_section_roles_are_distinct_and_return_single_curve_geometry(self):
        edges = [{'candidate_id':str(i),'length_mm':i+1,
                  'samples_mm':[i,0,0,i,1,0,i,2,0]} for i in range(10)]
        def accept():
            boxes = [w for w in self.widgets() if isinstance(w,tk.Listbox)]
            self.assertEqual(len(boxes),10)
            buttons = {w.cget('text'):w for w in self.widgets() if w.winfo_class()=='TButton'}
            for box in boxes:box.selection_set(0)
            buttons['确认选区'].invoke()
            self.assertTrue(buttons['取消'].winfo_exists())
            for i,box in enumerate(boxes):
                box.selection_clear(0,'end');box.selection_set(i);box.event_generate('<<ListboxSelect>>')
            buttons['确认选区'].invoke()
        self.root.after(50,accept)
        result = choose(self.root,edges,sections=True)
        self.assertEqual(list(result),[f'Section{clock}Source{i}' for clock in ('12','6') for i in range(1,6)])
        self.assertEqual(list(result.values()),[{k:e[k] for k in ('length_mm','samples_mm')} for e in edges])
        result['Section12Source1']['samples_mm'][0]=99
        self.assertEqual(edges[0]['samples_mm'][0],0)

    def test_section_suggestions_follow_anchors_and_reject_topology_changes(self):
        from clients.guide_selection import section_roles
        def edge(a,b):
            return {'samples_mm': [*a, *((x+y)/2 for x,y in zip(a,b)), *b], 'length_mm': 1}
        def loop(z, extra):
            points = [(0,0,z), (2,0,z), (3,0,z+1), (2,0,z+2), (0,0,z+3),
                      *extra, (-2,0,z+1)]
            return [edge(a,b) for a,b in zip(points,points[1:]+points[:1])]
        top = loop(10, [])
        low = [edge(e['samples_mm'][6:], e['samples_mm'][:3]) for e in loop(-10,[(-1,0,-8)])]
        curves = top + low
        guides = {'twelve':[edge((0,0,10),(0,-1,10))], 'six':[edge((0,-1,-10),(0,0,-10))]}
        expected = [3,0,5,4,2,6,12,11,10,8]
        self.assertEqual(list(section_roles(curves,guides).values()),expected)
        self.assertEqual(list(section_roles(curves[::-1],guides).values()),[12-i for i in expected])
        shifted = dict(guides, six=[edge((0,-1,-10),(0,-.000036,-10))])
        self.assertEqual(list(section_roles(curves,shifted).values()),expected)
        for wrong in ((.000036,0,-10), (0,.002,-10), (0,0,-10.000036)):
            self.assertFalse(section_roles(curves,dict(guides,six=[edge((0,-1,-10),wrong)])))
        # Nearby competing vertices and a gap within the section loop remain invalid.
        self.assertFalse(section_roles(curves+[edge((0,.0002,-10),(3,0,-9))],shifted))
        broken = [edge((0,.000036,10),(2,0,10))]+curves[1:]
        self.assertFalse(section_roles(broken, shifted))
        reverse = edge((2,0,10),(0,0,10))
        self.assertEqual(list(section_roles([reverse]+curves[1:],guides).values()),expected)
        shared={'continuous':[edge((0,0,-10),(0,-10,0)),edge((0,0,10),(0,-10,0))]}
        self.assertEqual(list(section_roles(curves,shared).values()),expected)
        self.assertEqual(list(section_roles(curves[::-1],shared).values()),[12-i for i in expected])
        self.assertFalse(section_roles(curves,dict(shared,**guides)))
        split=[edge((0,0,10),(1,0,10)),edge((1,0,10),(2,0,10))]+curves[1:]
        self.assertFalse(section_roles(split,shared))
        low_reversed=top+[edge((0,0,-10),(2,0,-10))]+low[1:]
        for bad in [curves[1:], low_reversed, curves+[top[0]], curves+[edge((0,0,-10),(3,0,9))]]:
            self.assertEqual(section_roles(bad,guides),{})
        self.assertEqual(section_roles(curves,dict(guides,six=guides['twelve'])),{})
        self.assertEqual(section_roles(curves,{}),{})
        def apply():
            dialog = next(w for w in self.widgets() if isinstance(w,tk.Toplevel))
            try:
                buttons = {w.cget('text'):w for w in self.widgets() if w.winfo_class()=='TButton'}
                buttons['建议截交角色'].invoke()
                buttons['确认选区'].invoke()
            finally:
                if dialog.winfo_exists():
                    dialog.destroy()
        self.root.after(50,apply)
        review = {}
        chosen = choose(self.root, curves, sections=True, guides=guides, review=review)
        self.assertEqual(review,{'sections':{'method':'accepted','pool':13,'choices':[]}})
        self.assertEqual(list(chosen.values()),[curves[i] for i in expected])

    def test_spoke_suggestions_start_empty_and_confirm_both_roles(self):
        def edge(a,b,z):
            return {'samples_mm':[0,a,z,0,(a+b)/2,z,0,b,z], 'length_mm':abs(b-a)}
        edges = [edge(-9,-5,1),edge(-5,-4,1),edge(-4,-3,1),
                 edge(-5,-9,-1),edge(-4,-5,-1),edge(-3,-4,-1)]
        guides = {'twelve':[edge(-5,0,4)], 'nine':[{'samples_mm':[0,-10,3,0,-11,0,0,-10,-3]}],
                  'six':[edge(-5,0,-4)]}
        def button(win, label):
            return next(w for w in win.winfo_children() if w.winfo_class()=='TButton' and w.cget('text')==label)
        empty, previews = [], []
        def fill(dialog, cancel=False):
            popup = next(w for w in dialog.winfo_children() if isinstance(w,tk.Toplevel))
            try:
                menus = [w for w in popup.winfo_children() if w.winfo_class()=='TCombobox']
                empty.append([m.current() for m in menus])
                canvas = next(w for w in popup.winfo_children() if isinstance(w,tk.Canvas))
                for menu in menus:
                    menu.current(1 if cancel else 0)
                    menu.event_generate('<<ComboboxSelected>>')
                previews.append((len(canvas.find_withtag('preview-edge')), len(canvas.find_withtag('preview-tip'))))
                button(popup, '取消' if cancel else '填入预览').invoke()
            finally:
                if popup.winfo_exists(): popup.destroy()
        def apply():
            dialog = next(w for w in self.widgets() if isinstance(w,tk.Toplevel))
            try:
                for name,cancel in (('中间段',False),('中间段',True),('辐板段',False)):
                    self.root.after(30, fill, dialog, cancel)
                    button(dialog,'查看'+name+'候选').invoke()
                button(dialog,'确认选区').invoke()
            finally:
                if dialog.winfo_exists(): dialog.destroy()
        review = {}
        self.root.after(50, apply)
        result = choose(self.root, edges, spoke_boundaries=True, guides=guides, review=review)
        self.assertEqual(empty,[[-1,-1],[0,0],[-1,-1]])
        self.assertEqual(previews,[(4,4)]*3)
        self.assertEqual(result['middle']['edges'],[edges[0],edges[3]])
        self.assertEqual(result['middle']['anchor_endpoints'],[{'edge':0,'endpoint':0},{'edge':1,'endpoint':1}])
        self.assertEqual(result['baffle']['edges'],[edges[2],edges[5]])
        self.assertEqual(review['middle'],{'method':'accepted','pool':6,'choices':[[1,3],[1,3]]})
        self.assertEqual(review['baffle']['method'],'accepted')

    def test_baffle_options_preserve_competing_paths_and_require_two_choices(self):
        from clients.guide_selection import baffle_options
        def edge(x,y,z,w):
            return {'samples_mm':[x,y,0,(x+z)/2,(y+w)/2,0,z,w,0], 'length_mm':1}
        edges = [edge(0,0,1,0),edge(1,0,2,0),edge(2,0,2,1),edge(3,0,2,0),
                 edge(0,4,1,4),edge(1,4,2,4),edge(2,4,3,4)]
        self.assertEqual(baffle_options(edges,0,0),[(3,1),(2,0)])
        self.assertEqual(baffle_options(edges,0,1),[])
        self.assertEqual(baffle_options(edges,4,0),[(6,0)])
        ranked = outline_order(edges)
        observed = []
        def button(win,text):
            return next(w for w in win.winfo_children() if w.winfo_class()=='TButton' and w.cget('text')==text)
        def choose_pair(dialog):
            prompt = next(w for w in dialog.winfo_children() if isinstance(w,tk.Toplevel))
            try:
                menus = [w for w in prompt.winfo_children() if w.winfo_class()=='TCombobox']
                observed.append([m.current() for m in menus])
                button(prompt,'填入预览').invoke()
                for m in menus:
                    m.current(0)
                button(prompt,'填入预览').invoke()
            finally:
                if prompt.winfo_exists():
                    prompt.destroy()
        def apply():
            dialog = next(w for w in self.widgets() if isinstance(w,tk.Toplevel))
            try:
                boxes = [w for w in self.widgets() if isinstance(w, tk.Listbox)]
                combos = [w for w in self.widgets() if w.winfo_class()=='TCombobox' and '首端' in w.cget('values')]
                for i,index in enumerate([0,4]):
                    boxes[i].selection_set(ranked.index(edges[index]))
                    combos[i].current(0)
                self.root.after(30, choose_pair, dialog)
                button(dialog,'查看辐板段候选').invoke()
                if edit:
                    combos[0].current(1)
                button(dialog,'确认选区').invoke()
            finally:
                if dialog.winfo_exists():
                    dialog.destroy()
        self.root.after(50, apply)
        edit = False
        review = {}
        result = choose(self.root,edges,spoke_boundaries=True,review=review)
        self.assertEqual(review['middle']['method'],'manual')
        self.assertEqual(review['baffle'],{'method':'accepted','choices':[[1,2],[1,1]],'pool':7})
        self.assertEqual(observed,[[-1,-1]])
        self.assertEqual(result['baffle']['edges'],[edges[3],edges[6]])
        self.assertEqual(result['baffle']['anchor_endpoints'],[{'edge':0,'endpoint':1},{'edge':1,'endpoint':0}])

        edit = True
        self.root.after(50, apply)
        result = choose(self.root,edges,spoke_boundaries=True,review=review)
        self.assertEqual(review['baffle']['method'],'edited')
        self.assertEqual(result['middle']['anchor_endpoints'][0]['endpoint'],1)

    def test_section_cancel_does_not_return_default_roles(self):
        def cancel():
            buttons = {w.cget('text'):w for w in self.widgets() if w.winfo_class()=='TButton'}
            buttons['确认选区'].invoke()
            buttons['取消'].invoke()
        self.root.after(50,cancel)
        review = {}
        self.assertIsNone(choose(self.root,self.edges,sections=True,review=review))
        self.assertEqual(review,{})


if __name__ == '__main__': unittest.main()
