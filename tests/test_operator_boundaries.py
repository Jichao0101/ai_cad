"""Architecture regressions without a running CAD host."""
import ast
from importlib.util import resolve_name
from inspect import signature
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from ai_cad.backends.catia.operations import CatiaOperations
from ai_cad.backends.catia.construction import SurfaceOperations
from ai_cad.backends.catia.slab import SolidOperations
from ai_cad.operators.cad.surfaces import Surfaces, Solids
from ai_cad.bootstrap.candidate import read_only
from ai_cad.bootstrap.offset_curve import curve_trial
from ai_cad.bootstrap.rim_chain import twelve_material
from ai_cad.core.catalog import Catalog
from ai_cad.domain.steering_wheel.material_stack import NAMES
from ai_cad.operators.cad import Operations
from ai_cad.operators.cad.offset_curve import OffsetCurve
from ai_cad.operators.geometry.projection import compare
from ai_cad.operators.geometry.roles import Role
from ai_cad.workflow.graphs.build_rim import steps
from ai_cad.workflow.nodes.steering_wheel import material_offset, material_sketch


class Boundaries(TestCase):
    def test_layers(self):
        root = Path(__file__).resolve().parents[1]/"src"/"ai_cad"
        for folder, forbidden in {
            "operators": {"domain", "workflow", "backends", "bootstrap"},
            "domain": {"backends", "workflow", "bootstrap"},
            "backends/catia": {"domain", "workflow", "bootstrap"},
            "workflow": {"bootstrap", "backends"},
        }.items():
            for path in (root/folder).rglob("*.py"):
                package = ".".join(path.parent.relative_to(root.parent).parts)
                for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
                    names = []
                    if isinstance(node, ast.ImportFrom):
                        base = resolve_name("."*node.level+(node.module or ""), package)
                        names = [base+"."+a.name for a in node.names]
                    if isinstance(node, ast.Import):
                        names = [a.name for a in node.names]
                    for name in names:
                        self.assertNotIn(".".join(name.split(".")[:2]), {"ai_cad."+s for s in forbidden}, path)
                    if folder != "backends/catia" and isinstance(node, ast.Attribute):
                        self.assertNotIn(node.attr, {"HybridBodies", "HybridShapeFactory", "GetWorkbench",
                                                     "CreateReferenceFromObject", "_oleobj_"}, path)

    def test_port_signatures_and_call_sites(self):
        for port, implementation in ((Operations, CatiaOperations), (Surfaces, SurfaceOperations),
                                     (Solids, SolidOperations)):
            for name, method in vars(port).items():
                if not name.startswith("_"):
                    self.assertEqual(list(signature(method).parameters),
                                     list(signature(getattr(implementation, name)).parameters))
        folder = Path(material_sketch.__file__).parent
        for path in [*folder.glob("*.py"), folder.parent/"surface.py", folder.parent/"section.py"]:
            port = {"slab": Solids, "strip": Surfaces, "section": Surfaces, "surface": Surfaces}.get(path.stem, Operations)
            for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(
                        node.func.value, ast.Name) and node.func.value.id == "ops":
                    signature(getattr(port, node.func.attr)).bind(
                        None, *node.args, **{kw.arg: kw.value for kw in node.keywords})

    def test_atomic_receipt_is_recorded_only_after_success(self):
        doc = Mock()
        ops = CatiaOperations(doc, Mock(), None, {})
        ops.offset(("G","D"), ("G","C"), ("G","P"), 2., False)
        self.assertEqual([row["operation"] for row in ops.writes], ["offset"])
        locked = CatiaOperations(doc, read_only, None, {})
        with self.assertRaises(PermissionError):
            locked.offset(("G","D"), ("G","C"), ("G","P"), 2., False)
        self.assertEqual(locked.writes, [])
        doc.Part.HybridShapeFactory.AddNewCurvePar.assert_called_once()

    def test_graph_protects_dependencies(self):
        with self.assertRaises(ValueError):
            list(steps(material=True))
        with self.assertRaises(ValueError):
            list(steps([("stations", "cad.rim_stations")]))
        self.assertNotIn("twelve_u", list(steps(placement=True))[-1]["args"])

    def test_catalog_distinguishes_single_curve_and_material_step(self):
        role = Role("skin", "surface", ("inputs",))
        scope = ("first_a", "first_b", "second_a", "second_b", "column", "skin")
        workspace = Mock(protected=scope, source=SimpleNamespace(
            roles=(role,), version="test", unavailable=lambda _: None))
        single = curve_trial(workspace, role, "cad.source", OffsetCurve(("G","C"), ("G","P"), .001))
        node = twelve_material(workspace)
        catalog = Catalog((single, node))
        self.assertEqual(catalog.entries["cad.twelve_material"].tool.kind, "composite")
        self.assertEqual(catalog.entries["cad.offset_curve"].tool.kind, "operator")
        with self.assertRaises(ValueError):
            single.validate(None, {"distance": -1, "reverse": False}, [])
        with self.assertRaises(PermissionError):
            read_only()


SAMPLES = [1,0,0, 2,0,0, 3,0,0]


def fake_ops():
    ops = Mock(spec=Operations)
    ops.current.return_value = True
    ops.plane.return_value = [0,0,0, 0,0,1, 1,0,0]
    ops.point.return_value = [2,0,10]
    ops.curve.return_value = (2, SAMPLES)
    ops.extraction.return_value = ("edge", True)
    reversed_keys = set()
    ops.reverse_offset.side_effect = lambda key, reverse: reversed_keys.add(key)
    ops.offset_state.side_effect = lambda key, *_: (2., key in reversed_keys, True)
    ops.closest.side_effect = lambda _, key: dict(first_mm=[2,0,0], second_mm=[2,0,2 if key in reversed_keys else -2],
                                                  minimum_mm=2.)
    return ops


class OffsetBehavior(TestCase):
    def setUp(self):
        self.parent = dict(passed=True, curves={k: dict(samples_mm=SAMPLES, length_mm=2, parent="edge") for k in NAMES})
        self.layers = dict(leather=.5, mat=.5, foam=1.)
        self.ops = fake_ops()

    def test_single_offset_has_no_direction_policy(self):
        single = OffsetCurve(("surface", "edge"), ("datum", "plane"), .001)
        args = dict(distance=2., reverse=False)
        first = single.build(self.ops, {"passed": True}, args)
        self.assertTrue(single.inspect(self.ops, {"passed": True}, args, first)["passed"])
        self.ops.offset.assert_called_once()
        self.ops.reverse_offset.assert_not_called()

    def test_step_flips_once_per_edge_and_never_replays_on_inspection(self):
        result = material_offset.build(self.ops, self.parent, self.layers)
        self.assertTrue(result["passed"])
        self.assertTrue(material_offset.inspect(self.ops, self.parent, self.layers, result)["passed"])
        self.assertEqual(self.ops.offset.call_count, 5)
        self.assertEqual(self.ops.reverse_offset.call_count, 5)
        self.ops.offset_state.side_effect = lambda *_: (2., True, False)
        self.assertFalse(material_offset.inspect(self.ops, self.parent, self.layers, result)["passed"])
        self.assertEqual(self.ops.offset.call_count, 5)

    def test_persistent_wrong_side_is_check_failure(self):
        self.ops.reverse_offset.side_effect = None
        self.assertFalse(material_offset.build(self.ops, self.parent, self.layers)["passed"])
        self.assertEqual(self.ops.reverse_offset.call_count, 5)

    def test_changed_source_stops_before_write(self):
        self.parent["curves"][NAMES[-1]]["parent"] = "different"
        with self.assertRaises(ValueError):
            material_offset.build(self.ops, self.parent, self.layers)
        self.ops.create_group.assert_not_called()

    def test_projection_checks_membership_not_identical_parameterization(self):
        shifted = [1,0,0, 2.01,0,0, 3,0,0]
        self.assertTrue(compare(2., SAMPLES, 2., shifted, 0., .001)["passed"])
        self.assertFalse(compare(2., SAMPLES, 2., shifted, .02, .001)["passed"])
