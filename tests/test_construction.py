"""Preconditions and effect verification. Offline tests never open the host."""
from dataclasses import replace
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from ai_cad.backends.catia.workspace import Workspace, clone, digest
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.construction import construction
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.construction import free_loop, same_boundary
from ai_cad.operators.geometry.roles import Role


def square():
    points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    edges = [{"id": str(i), "faces": ["face"], "kind": "free", "length_mm": 1.,
              "start_mm": a, "end_mm": b, "middle_mm": [(x + y) / 2 for x, y in zip(a, b)]}
             for i, (a, b) in enumerate(zip(points, points[1:] + points[:1]))]
    return {"status": "observed", "document": "sheet", "version": "v1", "roles": ["floor"],
            "faces": [{"id": "face"}], "frame": "part_absolute", "edges": edges}


class ConstructionTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = Mock(document="sheet", version="v1", pid=1, copy=self.root / "original.CATPart",
                           roles=(Role("floor", "Floor"), Role("roof", "Roof")))
        self.source.unavailable.return_value = None
        folder = self.root / "trials"
        folder.mkdir()
        self.workspace = Workspace(self.source, folder, ("roof",))

    def test_order_one_free_loop_and_match_reversed_result(self):
        data = square()
        data["edges"].reverse()
        loop = free_loop(data, list("0312"))
        self.assertEqual([e["id"] for e in loop], list("3210"))
        flipped = [dict(e, start_mm=e["end_mm"], end_mm=e["start_mm"]) for e in loop[::-1]]
        self.assertTrue(same_boundary(loop, flipped))
        flipped[0]["middle_mm"] = [0, 0, 1]
        self.assertFalse(same_boundary(loop, flipped))

    def test_unverified_or_disjoint_boundaries(self):
        for change in ({"faces": []}, {"faces": ["other"]}, {"kind": "shared"},
                       {"length_mm": 0}, {"start_mm": (0.0001, 0, 0)}):
            data = square()
            data["edges"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                free_loop(data, list("0123"))
        data = square()
        for edge in square()["edges"]:
            for key in ("start_mm", "end_mm"):
                edge[key] = [n + 5 for n in edge[key]]
            edge["id"] = "extra" + edge["id"]
            data["edges"].append(edge)
        with self.assertRaisesRegex(ValueError, "Multiple loops"):
            free_loop(data, [e["id"] for e in data["edges"]])

    def test_invalid_inputs_prevent_all_writes(self):
        write = Mock(side_effect=AssertionError("Unexpected write"))
        tools = [replace(b, implementation=write) for b in construction(self.workspace)]
        trial_tools = {t.tool.name for t in tools}
        scope = frozenset(trial_tools | {"model.decide", "cad.topology"})
        for tool, args in (
            ("cad.fill", {"surface": "floor", "edges": list("012")}),
            ("cad.fill", {"surface": "floor", "edges": list("0121")}),
            ("cad.fill", {"surface": "floor", "edges": list("012x")}),
            ("cad.extract", {"surface": "floor", "face": "stale"}),
            ("cad.extract", {"surface": "roof", "face": "face"}),
            ("cad.join", {"surface": "floor", "parent": "foreign"}),
        ):
            def decide(p):
                if not p["observations"]:
                    return {"tool": "cad.topology", "args": {"surface": "floor"}}
                return {"tool": tool, "args": args}

            app = assemble(Binding(Tool("model.decide", "model", "test"), decide),
                           Binding(Tool("cad.topology", "cad", "test"), lambda _: square()),
                           *tools, root=self.root, trial_tools=trial_tools, revision="test")
            view = app.run(Task("trial", "v1", scope, 4, "1", "sheet"))
            self.assertEqual(view["reason"], "invalid_binding")
        write.assert_not_called()
        self.assertFalse(list(self.workspace.root.iterdir()))

    def test_no_overwrite_or_stale_copy(self):
        source = self.source.copy
        source.write_bytes(b"baseline")
        target = self.workspace.root / "copy.CATPart"
        with self.assertRaises(ValueError):
            clone(source, target, "v0")
        clone(source, target, digest(source))
        with self.assertRaises(FileExistsError):
            clone(source, target, digest(source))
        with self.assertRaises(ValueError):
            self.workspace.paths("../outside")
        self.assertEqual(target.read_bytes(), b"baseline")

    def test_reconcile_requires_same_artifact_and_readback(self):
        cmd = {"operation_id": "run:2", "document": "sheet", "session": "1",
               "tool": "cad.extract", "args": {"input_version": "v1"}}
        artifact = fingerprint(cmd)
        path, proof = self.workspace.paths(artifact)
        self.assertEqual(self.workspace.reconcile(cmd)["status"], "unknown")
        path.write_bytes(b"candidate")
        path.chmod(stat.S_IREAD)
        receipt = dict(status="trial_ready", document="sheet", session="1", operation_id="run:2",
                       artifact=artifact, version=digest(path), input_version="v1", readback={"passed": True})
        proof.write_text(json.dumps(dict(command=cmd, receipt=receipt)), encoding="utf8")
        self.assertEqual(self.workspace.reconcile(cmd), receipt)
        path.chmod(stat.S_IWRITE)
        path.write_bytes(b"changed")
        path.chmod(stat.S_IREAD)
        self.assertEqual(self.workspace.reconcile(cmd)["status"], "unknown")
        self.assertEqual(path.read_bytes(), b"changed")
        path.chmod(stat.S_IWRITE)
