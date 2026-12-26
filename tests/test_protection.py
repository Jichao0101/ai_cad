from copy import deepcopy
from unittest import TestCase

from ai_cad.operators.geometry.protection import compare_protected


class ProtectionTests(TestCase):
    def setUp(self):
        surface = {"area_mm2": 2., "center_mm": [0., 0., 0.]}
        self.before = {"left": dict(surface, frame="part_absolute", faces=[dict(surface, id="f")],
            edges=[{"id": "e", "kind": "free", "faces": ["f"], "length_mm": 2.,
                    "start_mm": [-1., 0., 0.], "middle_mm": [0., 0., 0.], "end_mm": [1., 0., 0.]}])}
        self.after = deepcopy(self.before)

    def test_same_area_and_center_do_not_mask_changed_boundary(self):
        self.after["left"]["edges"][0]["middle_mm"][1] = .01
        self.assertEqual(compare_protected(self.before, self.after)["left"]["differences"], ["edge_samples:e"])

    def test_edge_reversal_allowed_but_lost_owner_fails(self):
        e = self.after["left"]["edges"][0]
        e["start_mm"], e["end_mm"] = e["end_mm"], e["start_mm"]
        self.assertTrue(compare_protected(self.before, self.after)["left"]["passed"])
        e["faces"] = []
        self.assertFalse(compare_protected(self.before, self.after)["left"]["passed"])

    def test_face_identity_and_missing_roles(self):
        self.after["left"]["faces"][0]["id"] = "other"
        self.assertFalse(compare_protected(self.before, self.after)["left"]["passed"])
        self.assertFalse(compare_protected(self.before, {})["left"]["passed"])
        self.assertEqual(compare_protected({}, {}), {})
