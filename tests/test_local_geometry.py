from math import pi
from unittest import TestCase

from ai_cad.bootstrap.local_geometry import read, evidence
from ai_cad.operators.geometry.neighborhood import nearest, profile, region
from ai_cad.operators.geometry.scene import scene
from tools.evaluation.qwen_geometry import checked, project


def strip(key, x):
    return dict(faces=[dict(id=key)], edges=[dict(
        id=key, kind="free", faces=[key], start_mm=[x, 0, 0], middle_mm=[x, 1, 0],
        end_mm=[x, 2, 0], length_mm=2)])


class LocalGeometry(TestCase):
    def setUp(self):
        self.rows = {"S1": strip("A", 0), "S2": strip("B", 1e-12), "S3": strip("C", 4)}
        self.view = scene(self.rows)[0]
        self.history = [dict(tool="cad.inspect", result=dict(
            rows=self.rows, version_scope="v", status="observed", surfaces={"S1": {}}))]

    def query(self, tool, **kw):
        output = read(dict(input_version="v", _context={"observations": self.history}, **kw), operation=tool)
        self.history.append(dict(tool=tool, result=output))
        return output

    def test_nearest_does_not_snap_or_classify(self):
        hit, = nearest(self.view, "S1", 1)
        self.assertEqual(hit["owner"], "S2")
        self.assertAlmostEqual(hit["sample_distance_mm"], 1e-12, places=16)
        self.assertEqual(len(self.view["points"]), 6)
        self.assertNotIn("cycles", hit)

    def test_only_exposed_coordinates_can_be_used(self):
        args = dict(first="E1", second="E3")
        self.query("cad.near", owner="S1")
        self.query("cad.region", owners=["S1"])
        with self.assertRaises(ValueError):
            checked("cad.bridge", args, self.history, "v")
        self.query("cad.region", owners=["S3"])
        self.assertEqual(checked("cad.bridge", args, self.history, "v")["second"][0], "S3")
        self.assertFalse(evidence(self.history, "changed"))
        with self.assertRaises(ValueError):
            checked("cad.bridge", args, self.history, "changed")

    def test_no_raw_rows_in_prompt(self):
        shown = project(dict(goal="test", remaining=2, observations=self.history, capabilities=[]))
        self.assertEqual(set(shown["observations"][0]["result"]), {"surfaces", "status"})

    def test_page_is_not_a_complete_neighborhood(self):
        page = region(self.view, list(self.rows), size=2)
        self.assertFalse(page["complete"])
        self.assertFalse(page["displacements"])
        self.assertEqual(page["next_edge"], "E3")
        self.assertIn("issue", self.query("cad.page", owners=["S1"], cursor="E1"))
        self.assertIn("issue", self.query("cad.region", owners=["unknown"]))

    def test_three_point_geometry(self):
        self.assertEqual(profile(self.view, "E1")["three_point_curvature_per_mm"], 0)
        self.view["edges"]["E1"].update(middle_mm=[1, 1, 0], length_mm=pi)
        self.assertAlmostEqual(profile(self.view, "E1")["three_point_curvature_per_mm"], 1)
        self.view["edges"]["E1"]["middle_mm"] = [0, 0, 0]
        self.assertIsNone(profile(self.view, "E1")["three_point_curvature_per_mm"])

    def test_component_and_region_chain_uses_the_real_plan_contract(self):
        from ai_cad.bootstrap.local_geometry import queries
        from ai_cad.contracts import Task
        from ai_cad.core.catalog import Catalog
        from ai_cad.workflow.dynamic.execute import begin, advance
        from ai_cad.workflow.dynamic.validate import compile_steps
        catalog = Catalog(queries())
        task = Task("observe", "v", frozenset(catalog.entries), 5, "pid", "doc")
        steps = compile_steps([
            dict(id="A", tool="cad.component", args={"owner": "S1"}, expect="owners"),
            dict(id="B", tool="cad.region", args={"owners": {"from": "A", "field": "owners"}}, expect="edges")
        ], catalog, task, 5)
        state = begin(steps, None)
        for expected in ("next_operation", "observed"):
            command = state["action"]
            result = self.query(command["tool"], **command["args"])
            state = advance(dict(state, remaining=3), result)
            self.assertEqual(state["outcome"], expected)
        self.assertEqual(set(result["edges"]), {"E1"})

    def test_open_trace_supplies_breakpoints_and_blocks_downstream(self):
        self.query("cad.region", owners=list(self.rows))
        issue = self.query("cad.trace", edges=["E1", "E2", "E3"])
        self.assertEqual(issue["closure"], "unverified")
        self.assertEqual(len(issue["breakpoints"]), 6)
        self.assertEqual(issue["ordered"], [])

    def test_component_preserves_exact_contact_and_near_miss(self):
        self.rows["S3"]["edges"][0]["end_mm"] = [0, 2, 0]
        self.assertEqual(self.query("cad.component", owner="S1")["owners"], ["S1", "S3"])
        self.assertEqual(self.query("cad.region", owners=["S1"])["external_contacts"], ["S3"])

    def test_examples_stay_within_observed_page(self):
        from tools.evaluation.qwen_geometry import local_examples
        page = region(self.view, ["S1", "S3"])
        examples = local_examples(page)
        self.assertEqual(len(examples), 1)
        self.assertEqual(set(examples[0]["args"].values()), {"E1", "E3"})

    def test_discovery_gates_all_writes_equally(self):
        from tools.evaluation.qwen_geometry import SPECS
        def visible():
            payload = dict(observations=self.history, remaining=5, goal="observe", capabilities=[
                dict(available=True, contract=dict(name=name, description="", inputs=[], outputs=[], writes=True))
                for name in SPECS])
            return {t["name"] for t in project(payload)["capabilities"]}
        self.assertFalse(visible())
        self.history.append(dict(tool="knowledge.lookup", result={"decision": "resolved"}))
        self.assertFalse(visible())
        self.query("cad.region", owners=["S1"])
        self.assertEqual(visible(), set(SPECS))

    def test_repeat_guard_ignores_order_and_keeps_pagination(self):
        from tools.evaluation.qwen_geometry import check_repetition
        self.query("cad.region", owners=["S1", "S2"])
        with self.assertRaises(ValueError):
            check_repetition(dict(tool="cad.region", args={"owners": ["S2", "S1"]}), self.history)
        check_repetition(dict(tool="cad.region", args={"owners": ["S3"]}), self.history)
        self.history[-1]["result"]["complete"] = False
        check_repetition(dict(tool="cad.region", args={"owners": ["S1", "S2"]}), self.history)

    def test_failed_trace_rejects_permutations(self):
        from tools.evaluation.qwen_geometry import check_repetition
        self.query("cad.region", owners=list(self.rows))
        self.query("cad.trace", edges=["E1", "E2", "E3"])
        with self.assertRaises(ValueError):
            check_repetition(dict(tool="cad.trace", args={"edges": ["E2", "E3", "E1"]}), self.history)
