"""Isolated seam checks use independent supports, never the trial as its own target."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from ai_cad.backends.catia.workspace import Workspace
from ai_cad.bootstrap.construction import construction
from ai_cad.contracts import Task
from ai_cad.operators.geometry.roles import Role
from ai_cad.operators.geometry.seam import SeamRule, sampled_seam, target_loop, trace_boundary


def observations():
    points = [[0, 0, 0], [2, 0, 0], [2, 2, 0], [0, 2, 0]]
    rows = []
    for i, (a, b) in enumerate(zip(points, points[1:] + points[:1])):
        role, face = "support" + str(i), "face" + str(i)
        edge = {"id": str(i), "faces": [face], "kind": "free", "length_mm": 2.,
                "start_mm": a, "end_mm": b, "middle_mm": [(x+y)/2 for x, y in zip(a, b)]}
        result = {"status": "observed", "document": "frame", "version": "v", "roles": [role],
                  "frame": "part_absolute", "edges": [edge], "faces": [{"id": face}]}
        rows.append({"tool": "cad.topology", "args": {"surface": role}, "result": result})
    return rows


class SeamTests(TestCase):
    def setUp(self):
        self.rows = observations()
        self.maps = {o["args"]["surface"]: o["result"] for o in self.rows}
        self.rule = SeamRule("hole", "fixture", .01, tuple(
            (k, tuple(r["edges"][0]["middle_mm"])) for k, r in self.maps.items()))

    def trace(self, ids, rows):
        return trace_boundary({"input_version": "v", "edges": list(ids),
                               "_context": {"observations": rows, "document": "frame"}}, rule=self.rule)

    def test_open_chain_localizes_both_breaks(self):
        result = self.trace("012", self.rows[:-1])
        self.assertEqual(result["closure"], "open_or_branched")
        self.assertEqual(result["unobserved"], ["support3"])
        self.assertEqual([p["point_mm"] for p in result["breakpoints"]], [[0, 0, 0], [0, 2, 0]])
        self.assertNotIn("ordered", result)
        self.assertEqual(self.trace("0123", self.rows)["ordered"], list("3210"))

    def test_stale_or_unobserved_support_stops(self):
        for update in ({"version": "stale"}, {"document": "another"}, {"status": "unavailable"},
                       {"roles": ["other"]}, {"frame": "unknown"}):
            newer = dict(self.rows[-1], result=dict(self.rows[-1]["result"], **update))
            self.assertEqual(self.trace("0123", self.rows + [newer])["status"], "unavailable")
        for ids in ("0123", "002", "012x", ""):
            self.assertEqual(self.trace(ids, self.rows[:-1])["status"], "unavailable")

    def test_measurement_is_independent_of_edge_order_and_direction(self):
        refs = target_loop(self.rule, self.maps)
        edges = [dict(e, start_mm=e["end_mm"], end_mm=e["start_mm"]) for e in refs[::-1]]
        passed = sampled_seam(self.rule, refs, edges)
        self.assertEqual(len(passed["samples"]), 12)
        self.assertTrue(passed["passed"])
        edges[0]["middle_mm"] = [1, 0, .05]
        failed = sampled_seam(self.rule, refs, edges)
        self.assertEqual(failed["reason"], "seam_deviation")
        self.assertEqual(failed["worst"]["candidate_mm"], [1, 0, .05])
        self.assertEqual(failed["worst"]["support"], "support0")
        self.assertEqual(failed["max_deviation_mm"], .05)
        self.assertFalse(sampled_seam(self.rule, refs, edges[:-1])["passed"])
        self.assertFalse(sampled_seam(self.rule, refs, [edges[0]] * 4)["passed"])

    def test_measurement_rejects_missing_reference_or_invalid_rule(self):
        for update in ({"source": ""}, {"limit_mm": float("nan")}, {"limit_mm": -1.}):
            with self.assertRaises(ValueError):
                replace(self.rule, **update)
        self.maps["support0"]["edges"][0]["middle_mm"] = [1, 0, .001]
        with self.assertRaises(ValueError):
            target_loop(self.rule, self.maps)

    def test_region_write_requires_a_validated_chain(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = Mock(document="frame", version="v", copy=root.parent / "sheet.CATPart",
                          roles=tuple(Role(s, s) for s in self.rule.supports))
            with self.assertRaises(ValueError):
                Workspace(source, root, (), self.rule)
            workspace = Workspace(source, root, self.rule.supports, self.rule)
            fill, = [b for b in construction(workspace) if b.tool.name == "cad.fill"]
            task = Task("frame", "v", frozenset({"cad.fill"}), 3, "1", "frame")
            args = dict(surface="hole", input_version="v", edges=list("3210"))
            result = self.trace("0123", self.rows)
            valid = self.rows + [{"tool": "cad.boundary", "result": result}]
            fill.validate(task, args, valid)
            for update in ({"closure": "open_or_branched"}, {"version": "old"}, {"region": "other"},
                           {"ordered": list("0123")}, {"document": "other"}):
                history = valid + [{"tool": "cad.boundary", "result": dict(result, **update)}]
                with self.assertRaises(ValueError):
                    fill.validate(task, args, history)
            with self.assertRaises(ValueError):
                fill.validate(task, args, self.rows)
