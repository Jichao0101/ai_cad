"""Offline checks for the fixed synthetic evaluation. No model or CATIA connection."""
from unittest import TestCase
from unittest.mock import patch

from tools.evaluation.qwen_sheet import checked_inspect, project


class SheetTests(TestCase):
    def test_rule_only_tightens_original_geometry_checks(self):
        for original, area, passed in ((True, 920., False), (True, 980., True), (False, 1000., False)):
            result = {"passed": original, "surface": {"area_mm2": area}}
            with patch("tools.evaluation.qwen_sheet.surface.inspect", return_value=result):
                self.assertIs(checked_inspect(None, {"tool": "cad.extrapolate"}, {})["passed"], passed)

    def test_model_receives_parameter_reference_and_no_internal_file_metadata(self):
        entry = dict(tool="cad.extrapolate", args={"length": 3.},
                     step={"args": {"length": {"parameter": "small"}}},
                     result=dict(status="check_failed", before_save={"path": "private"},
                                 readback={"surface": {"area_mm2": 920., "center_mm": [0, 0, 0]}}))
        ctx = project(dict(observations=[entry], capabilities=[], remaining=5, parameters=[], goal="test"))
        self.assertNotIn("private", str(ctx))
        self.assertEqual(ctx["observations"][0]["args"]["length"], {"parameter": "small"})
