from types import SimpleNamespace
from unittest import TestCase

from ai_cad.operators.geometry.section import Station, verify_section
from ai_cad.operators.geometry.construction import validate_inputs


class SectionTests(TestCase):
    def test_length_plane_and_sample_changes_are_independent(self):
        rule = Station("cut", "fixture", "X", 2., 4., .01)
        points = [[2, y, 0] for y in (0, 2, 4)]
        row = {"points_mm": points, "length_mm": 4.}
        check = verify_section(rule, row, dict(row, points_mm=points[::-1]))
        self.assertTrue(check["meets_rule"] and check["reopened_consistent"])
        for change in ({"length_mm": 5.}, {"points_mm": [points[0], [3, 2, 0], points[2]]}):
            self.assertFalse(verify_section(rule, row, dict(row, **change))["meets_rule"])
        moved = dict(row, points_mm=[[2, y, 1] for y in (0, 2, 4)])
        self.assertFalse(verify_section(rule, row, moved)["reopened_consistent"])
        with self.assertRaises(ValueError):
            verify_section(rule, row, dict(row, length_mm=float("nan")))

    def test_only_successful_current_fill(self):
        task = SimpleNamespace(input_version="v", session="s", document="d")
        args = dict(input_version="v", parent="p", cutter="middle")
        parent = dict(vars(task), status="trial_ready", artifact="p")

        def validate(tool, **changes):
            return validate_inputs(task, args, [{"tool": tool, "result": dict(parent, **changes)}],
                                   operation="cad.section", allowed=("middle",), protected=())

        self.assertEqual(validate("cad.fill"), parent)
        for changes in ({"session":"other"}, {"input_version":"older"}, {"status":"check_failed"}):
            with self.assertRaises(ValueError):
                validate("cad.fill", **changes)
        with self.assertRaises(ValueError):
            validate("cad.extract")
