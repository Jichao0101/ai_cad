"""Offline safety tests for the V5 geometry reader and controlled reference check."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from ai_cad.backends.catia.geometry import incidence, matching_surfaces
from ai_cad.operators.geometry.roles import Role, resolve
from ai_cad.backends.catia.reader import Source
from ai_cad.bootstrap.geometry import geometry
from ai_cad.contracts import Task
from ai_cad.core.catalog import Catalog
from ai_cad.core.executor import Executor


class ObservationTests(TestCase):
    def setUp(self):
        self.source = Source(1, Path("CNEXT.exe").resolve(), "copy", Path("x.CATPart").resolve(),
                             "v1", (Role("fold", "F", ("G",)), Role("side", "S", ("G",))))
        self.task = Task("observe", "v1", frozenset({"cad.topology", "cad.distance"}), 3, "1", "copy")

    def test_edge_requires_two_exact_face_identities(self):
        a, b = "Face:(Brp:(A;0);None:())", "Face:(Brp:(A;1);None:())"
        ref = f"Selection_REdge:(Edge:({a};{b};None:(Limits1:()));Join;Z0)"
        names = {a: "first", b: "second"}
        self.assertEqual(incidence(ref, names), ("shared", ["first", "second"]))
        for broken in [ref[:-1], ref.replace(a, b), ref.replace("A;0", "A;01"),
                       ref.replace("REdge", "Unexpected"), ref.replace(a, f"Hidden:({a})")]:
            self.assertEqual(incidence(broken, names), ("unknown", []))
        self.assertEqual(incidence(ref, {a: "first"}), ("unknown", []))

    def test_free_edge_does_not_guess_face_or_repair_intent(self):
        border = "Selection_BorderREdge:(BEdge:(Brp:(A;1);None:());Join;Z0)"
        self.assertEqual(incidence(border, {"a": "f1", "b": "f2"}), ("free", []))
        self.assertEqual(incidence(border, {"a": "f1"}), ("free", ["f1"]))

    def test_duplicate_names_do_not_select_first(self):
        def values(*items):
            return SimpleNamespace(Count=len(items), Item=lambda i: items[i-1])
        group = SimpleNamespace(Name="G", HybridShapes=values(SimpleNamespace(Name="F")))
        doc = SimpleNamespace(Part=SimpleNamespace(HybridBodies=values(group, group)))
        self.assertEqual(len(list(matching_surfaces(doc, "F", ("G",)))), 2)
        with self.assertRaises(ValueError):
            replace(self.source, roles=self.source.roles * 2)

    @patch("ai_cad.backends.catia.reader.connect")
    def test_wrong_session_document_version_never_open(self, connect):
        catalog = Catalog(geometry(self.source))
        for field in ("session", "document", "input_version"):
            task = replace(self.task, **{field: "wrong"})
            reply = Executor(catalog, task)("cad.topology", {"input_version": task.input_version,
                                                             "surface": "fold"})
            self.assertEqual(reply["reason"], "wrong_document_or_session")
        connect.assert_not_called()

    @patch("ai_cad.backends.catia.reader.connect")
    def test_no_path_or_unbound_target(self, connect):
        for payload in ({"surface": "../other"}, {"surface": "fold", "file": "other"},
                        {"surface": ["fold"]}):
            result = self.source.read("topology", dict(payload, input_version="v1"))
            self.assertEqual(result["status"], "unavailable")
        duplicate = self.source.read("distance", dict(input_version="v1", first="fold", second="fold"))
        self.assertEqual(duplicate["reason"], "duplicate_target")
        connect.assert_not_called()

    def test_catalog_pins_role_mapping_independent_of_order(self):
        def version(source):
            return Catalog(geometry(source)).version
        self.assertEqual(version(self.source), version(replace(self.source, roles=self.source.roles[::-1])))
        self.assertNotEqual(version(self.source), version(replace(self.source, roles=(Role("fold", "S", ("G",)),))))
