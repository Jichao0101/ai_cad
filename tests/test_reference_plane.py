import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from ai_cad.bootstrap.reference_plane import validate
from math import dist
from ai_cad.operators.geometry.symmetry import MM, delta, sumprod


def check_shift(before, after, shift):
    a, b = before["symmetry"], after["symmetry"]
    points = [dist(delta(q, p), [0, shift, 0]) for field in ("points_mm", "midpoints_mm")
              for p, q in zip(a["basis"][field], b["basis"][field], strict=True)]
    travel = sumprod(delta(after["point_mm"], before["point_mm"]), (0, 1, 0))
    if (not before["passed"] or not after["passed"] or max(points) > MM or abs(travel-shift) > MM
            or a["parents"] != b["parents"] or abs(after["signed_distance_mm"]-before["signed_distance_mm"]) > MM):
        raise ValueError("Associative motion not verified")
    return travel


class Offset(unittest.TestCase):
    def setUp(self):
        self.task = SimpleNamespace(document="doc", session="12", input_version="sha")
        self.workspace = Mock()
        self.workspace.source = SimpleNamespace(document="doc", pid=12, version="sha")
        self.args = dict(offset=-30, input_version="sha", parent="plane")
        self.result = dict(status="trial_ready", artifact="plane")
        self.workspace.lookup.return_value = (None, self.result)
        self.history = [dict(tool="cad.symmetry_plane", result=self.result)]

    def check(self, **changes):
        validate(self.task, dict(self.args, **changes), self.history, workspace=self.workspace)

    def test_signed_distance(self):
        self.check()
        self.check(offset=30)
        for n in (0, 1e-7, float("nan"), True, "5"):
            with self.assertRaises(ValueError):
                self.check(offset=n)

    def test_reuse_plane_after_failed_offset_and_reinspection(self):
        self.history.extend([
            dict(tool="cad.reference_plane", result=dict(status="check_failed", artifact="bad")),
            dict(tool="cad.topology", result=dict(status="observed")),
        ])
        self.check()
        self.workspace.lookup.assert_called_once_with("plane")
        self.history.append(dict(tool="cad.symmetry_plane", result=dict(self.result, artifact="new")))
        with self.assertRaises(ValueError):
            self.check()
        self.workspace.lookup.assert_called_once_with("plane")

    def test_wrong_support(self):
        with self.assertRaises(ValueError):
            self.check(parent="midpoints")
        self.history[0]["tool"] = "cad.pair_midpoints"
        with self.assertRaises(ValueError):
            self.check()

    def test_stale_plane(self):
        self.workspace.lookup.return_value = (None, dict(self.result, version="changed"))
        with self.assertRaises(ValueError):
            self.check()

    def test_downstream_frozen(self):
        def row(point, plane):
            basis = dict(points_mm=[[0, point, 0]]*4, midpoints_mm=[[0, point, 0]]*2)
            return dict(passed=True, symmetry=dict(basis=basis, parents=["center", "axis"]),
                        point_mm=[0, plane, 0], signed_distance_mm=30)

        baseline = row(0, 30)
        self.assertEqual(check_shift(baseline, row(5, 35), 5), 5)
        for after in (row(5, 30), row(0, 35)):
            with self.assertRaises(ValueError):
                check_shift(baseline, after, 5)
