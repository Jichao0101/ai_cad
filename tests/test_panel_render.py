import unittest
from clients.panel.__main__ import Panel,tk


class PanelTests(unittest.TestCase):
    def test_render_before_connection_and_after_binding(self):
        root=tk.Tk()
        root.withdraw()
        try:
            panel=Panel(root,0,connect_service=False)
            self.assertIsNone(panel.binding)
            base=dict(task="test", study=False, mode="design")
            panel.restore(dict(base,status="binding",messages=[dict(text="选择设计对象")]))
            self.assertIsNotNone(panel.binding)
            panel.restore(dict(base,status="review",messages=[dict(user="构建方向盘骨架"),
                          dict(text="完成",armature="模型",rows=[dict(key="key")])]))
            self.assertIsNone(panel.binding)
            self.assertEqual(panel.last["armature"],"模型")
            root.update_idletasks()
        finally:
            root.destroy()
