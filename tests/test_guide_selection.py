import tkinter as tk
import unittest
from clients.guide_selection import choose


class GuideSelectionTests(unittest.TestCase):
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

    def test_real_tk_confirm_returns_geometry_not_display_ids(self):
        def accept():
            boxes = [w for w in self.widgets() if isinstance(w, tk.Listbox)]
            for i, box in enumerate(boxes):
                box.selection_set(i); box.event_generate('<<ListboxSelect>>')
            next(w for w in self.widgets() if w.winfo_class() == 'TButton' and w.cget('text') == '确认选区').invoke()
        self.root.after(50, accept)
        result = choose(self.root, self.edges)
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


if __name__ == '__main__': unittest.main()
