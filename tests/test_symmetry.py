import unittest

from ai_cad.operators.geometry.symmetry import solve, plane_errors


class Basis(unittest.TestCase):
    def setUp(self):
        self.points = [[5, 1, 0], [5, 5, 0], [7, 6, 0], [7, 0, 0]]
        self.column = [5, 3, 1]
        self.axis = [0, 0, 1]
        self.positive = [0, 1, 0]

    def solve(self):
        return solve(self.points, self.column, self.axis, self.positive)

    def test_translated_reversed(self):
        basis = self.solve()
        self.assertEqual(basis["midpoints_mm"], [[5, 3, 0], [7, 3, 0]])
        self.assertEqual(basis["maximum_pair_deviation_mm"], 0)
        self.assertEqual(basis["normal"], self.positive)
        for y in (3, 4):
            m = plane_errors(basis, [0, y, 1, 1, 0, 0, 0, 0, 1])
            self.assertEqual(m["plane_error_mm"], y-3)
            self.assertEqual(m["normal_error"], 0)

    def test_bad_pairs(self):
        for point in ([7, 6, 0], [7, 0.01, 0], [7.01, 0, 0]):
            self.points[-1] = point
            with self.assertRaises(ValueError):
                self.solve()

    def test_column(self):
        for self.column, self.axis in (([5, 4, 0], self.axis), ([5, 3, 0], [1, 0, 0]),
                                       (self.column, [1, 1, 0])):
            with self.assertRaises(ValueError):
                self.solve()

    def test_orientation(self):
        self.positive = [1, 0, 0]
        with self.assertRaises(ValueError):
            self.solve()


class BasisBinding(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from ai_cad.bootstrap.symmetry import validate
        from functools import partial
        self.task = SimpleNamespace(document="doc", session="23", input_version="sha")
        self.workspace = Mock()
        self.workspace.source = SimpleNamespace(document="doc", pid=23, version="sha")
        self.validate = partial(validate, self.task, workspace=self.workspace)

    def test_observation_required(self):
        args = {"input_version": "sha"}
        obs = {"tool": "cad.symmetry_inputs", "result": {
            "status": "observed", "document": "doc", "version": "sha", "basis": {"points_mm": [1]}}}
        self.validate(args, [obs], full=False)
        for field, value in (("version", "old"), ("document", "other"), ("status", "unavailable")):
            with self.assertRaises(ValueError):
                self.validate(args, [dict(obs, result={**obs["result"], field: value})], full=False)
        with self.assertRaises(ValueError):
            self.validate(args, [], full=False)

    def test_plane_requires_bound_parent(self):
        args = {"input_version": "sha", "parent": "parent"}
        result = {"status": "trial_ready", "artifact": "parent"}
        history = [{"tool": "cad.pair_midpoints", "result": result}]
        self.workspace.lookup.return_value = (None, result)
        self.validate(args, history, full=True)
        with self.assertRaises(ValueError):
            self.validate(dict(args, parent="other"), history, full=True)
        self.workspace.lookup.return_value = (None, dict(result, status="check_failed"))
        with self.assertRaises(ValueError):
            self.validate(args, history, full=True)
