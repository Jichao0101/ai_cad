"""Role matching is independent of input order and conservative on missing evidence."""
from dataclasses import replace
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from ai_cad.backends.catia.reader import Source, select_source
from ai_cad.operators.geometry.roles import Role, resolve


class RoleResolutionTests(TestCase):
    def setUp(self):
        self.role = Role("roof", "Roof", area_mm2=(799., 801.),
                         center_mm=((19., 21.), (9., 11.), (8., 10.)))
        self.a = {"ref": "a", "version": "v1", "indices": [1, 1], "area_mm2": 800.,
                  "center_mm": [20., 10., 5.]}
        self.b = dict(self.a, ref="b", version="v2", center_mm=[20., 10., 9.])
        self.c = dict(self.b, ref="c", indices=[1, 2, 1], area_mm2=600.)

    def test_permutation_and_distinct_differences(self):
        result = resolve(self.role, [self.c, self.a, self.b])
        self.assertEqual(result, resolve(self.role, [self.a, self.b, self.c]))
        self.assertEqual(result["selected"], "b")
        self.assertEqual([v["differences"] for v in result["candidates"]],
                         [["center_z_mm"], [], ["area_mm2"]])

    def test_missing_ambiguous_stale_and_unknown_do_not_bind(self):
        cases = [([], None, "no_match"), ([self.a], None, "no_match"),
                 ([self.b, self.b], None, "ambiguous"), ([self.b], "a", "stale_reference"),
                 ([self.b, dict(self.a, unverified=True)], None, "incomplete_evidence")]
        for rows, prior, reason in cases:
            with self.subTest(reason=reason):
                result = resolve(self.role, rows, previous=prior)
                self.assertEqual(result["reason"], reason)
                self.assertNotIn("selected", result)
                self.assertEqual(len(result["candidates"]), len(rows))

    def test_invalid_intervals_rejected(self):
        for bounds in ((3., 1.), (True, 1.), (0., float("inf")), (float("nan"), 1.), (-1., 1.)):
            with self.assertRaises(ValueError):
                replace(self.role, area_mm2=bounds)
        with self.assertRaises(ValueError):
            replace(self.role, center_mm=((0., 1.),))

    @patch("ai_cad.backends.catia.reader.connect")
    def test_no_mixed_hosts_or_unapproved_roles(self, connect):
        source = Source(1, Path("CNEXT.exe").resolve(), "doc", Path("A.CATPart").resolve(),
                        "v1", (self.role,))
        with self.assertRaises(ValueError):
            select_source((source, replace(source, pid=2)), self.role)
        with self.assertRaises(ValueError):
            select_source((source,), replace(self.role, area_mm2=None))
        connect.assert_not_called()
