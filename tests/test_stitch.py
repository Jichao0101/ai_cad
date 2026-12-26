from unittest import TestCase
from ai_cad.operators.geometry.stitch import verify_stitch
from ai_cad.operators.geometry.zone import ZoneRule


class StitchTests(TestCase):
    def setUp(self):
        self.rule = ZoneRule("A", "fixture", 0.01, "rules", (("A", ("x", "y", "z")),))
        self.patch = dict(id="p", area_mm2=4., center_mm=[1., 1., 0.])
        self.supports = {r: dict(id=r, area_mm2=2., center_mm=[i, 0., 0.]) for i, r in enumerate("xyz")}
        pts = [[0.,0.,0.], [2.,0.,0.], [1.,2.,0.]]
        self.targets = [dict(id=r, role=r, start_mm=a, end_mm=b,
                             middle_mm=[(u+v)/2 for u,v in zip(a,b)])
                        for r,a,b in zip("xyz",pts,pts[1:]+pts[:1])]
        self.joined = {"faces": [self.patch, *self.supports.values()],
                       "edges": [dict(e, kind="shared", faces=[e["role"], "p"]) for e in self.targets]}

    def result(self):
        return verify_stitch(self.rule, self.targets, self.patch, self.supports, self.joined)

    def test_correct_positions_but_wrong_owner(self):
        self.assertTrue(self.result()["passed"])
        self.joined["edges"][0]["faces"] = ["p","y"]
        self.assertEqual(self.result()["reason"], "wrong_seam_owner")

    def test_missing_shared_edge(self):
        self.joined["edges"][0]["kind"] = "free"
        self.assertFalse(self.result()["passed"])

    def test_changed_face_and_shifted_samples(self):
        self.joined["faces"][0] = dict(self.patch, area_mm2=3.)
        self.assertFalse(self.result()["passed"])
        self.joined["faces"][0] = self.patch
        self.joined["edges"][1]["middle_mm"] = [3.,3.,0.]
        self.assertFalse(self.result()["passed"])
