from dataclasses import replace
from unittest import TestCase

from ai_cad.domain.steering_wheel.surfaces import Surface, SurfaceRole as Role, SurfaceSet
from ai_cad.domain.steering_wheel.patch import RepairScope, inspect_boundary, fill_patch


class SurfaceContracts(TestCase):
    def setUp(self):
        self.fields = SurfaceSet("input")
        self.original = Surface(Role.ORIGINAL, "input", "obj1", 1)
        self.repaired = Surface(Role.REPAIRED, "input", "obj2", 1)
        self.foam = Surface(Role.FOAM_DESIGN, "input", "obj3", 1)
        self.fields.publish(self.original)
        self.fields.publish(self.repaired, self.original)
        self.fields.publish(self.foam, self.repaired)
        self.fields.accept_product("armature", self.repaired, "a1")
        self.fields.accept_product("foam", self.foam, "f1")
        self.scope = RepairScope(self.original, "target", "trial", "fixture-rules")
        self.query = {"surface": self.original.ref(), "region": self.scope.region}
        self.args = dict(self.query, boundary=["e1", "e2"], supports=["s1"],
                         rule_version=self.scope.rule_version)
        self.observed = dict(self.args, status="observed", closed=True, editable=True, unit="mm")

    def test_t1_authorized_trial_only(self):
        self.assertEqual(inspect_boundary(self.scope, self.fields, self.query), self.original)
        self.assertEqual(fill_patch(self.scope, self.fields, self.args, self.observed), "trial")
        with self.assertRaises(ValueError):
            replace(self.scope, candidate="input")

    def test_t2_open_t3_protected_and_unverified(self):
        for change in (dict(closed=False), dict(editable=False), dict(unit="m"),
                       dict(boundary=["other"]), dict(supports=[]), dict(status="unknown")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                fill_patch(self.scope, self.fields, self.args, dict(self.observed, **change))
        for change in (dict(rule_version="other"), dict(region="protected"), dict(tolerance=10)):
            with self.assertRaises(ValueError):
                fill_patch(self.scope, self.fields, dict(self.args, **change), self.observed)

    def test_field_contract_and_run_isolation(self):
        ref = self.original.ref()
        for bad in ({}, self.foam.ref(), dict(ref, document="unrelated"), dict(ref, revision=True),
                    dict(ref, revision="1"), dict(ref, object_id=12), dict(ref, revision=2)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.fields.require(Role.ORIGINAL, bad)
        other = SurfaceSet("input")
        other.publish(replace(self.original, revision=2))
        with self.assertRaises(ValueError):
            other.require(Role.ORIGINAL, ref)
        self.assertEqual(self.fields.require(Role.ORIGINAL, ref), self.original)

    def test_dependencies_and_stale_confirmation(self):
        changed = self.fields.publish(replace(self.foam, revision=2), self.repaired)
        self.assertEqual(changed, {"foam_design", "foam"})
        self.assertEqual(self.fields.approvals(), {"armature": "a1"})
        with self.assertRaises(ValueError):
            self.fields.accept_product("foam", self.foam, "stale")
        self.fields.accept_product("foam", replace(self.foam, revision=2), "f2")
        changed = self.fields.publish(replace(self.repaired, revision=2), self.original)
        self.assertEqual(changed, {"repaired", "armature", "foam_design", "foam"})
        self.assertEqual(self.fields.approvals(), {})
        with self.assertRaises(ValueError):
            self.fields.require(Role.FOAM_DESIGN, self.foam.ref())
        self.fields.publish(replace(self.original, revision=2))
        with self.assertRaises(ValueError):
            fill_patch(self.scope, self.fields, self.args, self.observed)
