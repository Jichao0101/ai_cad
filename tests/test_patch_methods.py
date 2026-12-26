"""Offline invariants for alternative methods and an independent geometric check."""
from types import SimpleNamespace
from unittest import TestCase

from ai_cad.application.stages import Stage, StagePlan
from tools.evaluation.qwen_repair import METHODS, gauge, validate


class InterchangeableMethods(TestCase):
    def test_exit_requires_same_checks_for_every_admitted_method(self):
        phase = Stage("patch", "original", METHODS[0], ("matched", "protected_unchanged"),
                      METHODS, alternatives=METHODS[1:])
        bound = StagePlan("x", "input", "v", (phase,)).bind("patch")
        for method in (*METHODS, "other"):
            result = dict(status="trial_ready", artifact="a", operation_id="op", version="v2",
                          readback=dict(passed=True, matched=True, protected_unchanged=True))
            state = dict(observations=[dict(tool=method, args={}, result=result)])
            self.assertEqual(bound.ready(state), method in METHODS)
            result["readback"]["matched"] = False
            self.assertFalse(bound.ready(state))
        with self.assertRaises(ValueError):
            Stage("patch", "original", METHODS[0], ("matched",), METHODS, alternatives=("other",))

    def test_unobserved_loop_is_rejected(self):
        history = [dict(tool="knowledge.lookup", result=dict(decision="resolved")),
                   dict(tool="cad.inspect", result=dict(loops={}))]
        with self.assertRaises(ValueError):
            validate(SimpleNamespace(input_version="v"), dict(loop="invented", input_version="v"),
                     history, method="cad.fill")

    def test_equal_area_and_center_do_not_mask_boundary_error(self):
        points = [(0, 0, 0), (40, 0, 0), (40, 20, 0), (0, 20, 0)]
        edges = [dict(start_mm=p, end_mm=q, middle_mm=[(x+y)/2 for x, y in zip(p, q)])
                 for p, q in zip(points, points[1:] + points[:1])]
        shape = dict(edges=edges, faces=[{}], area_mm2=800., center_mm=[20., 10., 0.])
        self.assertTrue(gauge(shape)["matched"])
        edges[2]["middle_mm"][2] = 1.
        self.assertFalse(gauge(shape)["matched"])
