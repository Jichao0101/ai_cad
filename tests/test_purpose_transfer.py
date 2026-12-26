from unittest import TestCase
from tools.transfer.purpose import TOPICS, assess, supplement


class PurposeTests(TestCase):
    def setUp(self):
        binding = supplement()
        self.edition = binding.tool.version
        self.zones = {"boundary.A": ("x", "y"), "boundary.B": ("b", "c")}
        self.rows = [{"tool": "knowledge.lookup", "args": {"topic": t},
                      "result": binding.implementation({"input_version": "v", "topic": t})} for t in TOPICS]
        base = dict(document="sheet", version="v", frame="part_absolute", status="observed")
        for name, x in zip("xybc", range(4)):
            edge = dict(id=name, start_mm=[x,0,0], middle_mm=[x,1,0], end_mm=[x,2,0])
            self.rows.append(dict(tool="cad.topology", args={"surface": name}, result=dict(base, edges=[edge])))
        loop = dict(edges=["x","y"], supports=["x","y"])
        self.rows.append(dict(tool="evidence.openings", result=dict(base, loops=[loop], unresolved=[])))

    def test_require_all_evidence_and_known_plane(self):
        full = assess(self.rows, self.edition, self.zones, True)
        self.assertEqual(full["decision"], "preserve")
        self.assertEqual(full["protected"], ["b","c"])
        for i in range(3):
            result = assess(self.rows[:i]+self.rows[i+1:], self.edition, self.zones, True)
            self.assertEqual(result["decision"], "review")
        self.rows[3]["result"]["edges"][0]["middle_mm"][0] = .1
        self.assertEqual(assess(self.rows, self.edition, self.zones, True)["decision"], "review")

    def test_stale_knowledge_ambiguous_plane_and_role_mismatch(self):
        self.assertEqual(assess(self.rows, "old", self.zones, True)["decision"], "review")
        self.assertEqual(assess(self.rows, self.edition, self.zones, False)["decision"], "review")
        for name in ("start_mm","middle_mm","end_mm"):
            self.rows[4]["result"]["edges"][0][name][0] = 0
        self.assertEqual(assess(self.rows, self.edition, self.zones, True)["decision"], "review")
