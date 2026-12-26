from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.evaluation.inventory import digest
from tools.evaluation.partition import Case, Release, approved_inputs, partition


class SplitTests(TestCase):
    base = Case("a", "p1", "f1", "a"*64, "development", "synthetic")
    other = Case("b", "p2", "f2", "b"*64, "holdout", "paired")

    def test_disjoint_groups(self):
        self.assertEqual(len(partition([self.base, self.other])), 2)
        for delta in (dict(project=" P1"), dict(family="F1"), dict(original_hash="a"*64),
                      dict(family=""), dict(project="unknown"), dict(case_id="a")):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                partition([self.base, replace(self.other, **delta)])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.staging = Path(tmp.name) / "input"
        self.evaluation = Path(tmp.name) / "answers"
        self.staging.mkdir()
        self.evaluation.mkdir()
        self.file = self.staging / "A.CATPart"
        self.file.write_bytes(b"test input")
        self.release = Release("a", self.file.name, digest(self.file), "approval-A", True, True)

    def approved(self, item, case=None, group="development"):
        return approved_inputs([case or self.base, self.other], [item], self.staging, self.evaluation, group)

    def test_no_answer_or_unverified_asset(self):
        self.assertEqual(self.approved(self.release), [self.file.resolve()])
        self.assertEqual(self.approved(self.release, group="holdout"), [])
        for change in (dict(answer_removed=False), dict(references_verified=False), dict(review_ref=""),
                       dict(relative_file=str(self.file)), dict(input_hash="0"*64)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.approved(replace(self.release, **change))
        with self.assertRaises(ValueError):
            self.approved(self.release, replace(self.base, source="finished_only"))
        (self.evaluation / "renamed.CATPart").write_bytes(self.file.read_bytes())
        with self.assertRaises(ValueError):
            self.approved(self.release)

    def test_no_escape_or_overlapping_roots(self):
        (self.staging.parent / "x.CATPart").write_bytes(b"test input")
        with self.assertRaises(ValueError):
            self.approved(replace(self.release, relative_file="../x.CATPart"))
        with self.assertRaises(ValueError):
            approved_inputs([], [], self.staging.parent, self.evaluation, "holdout")
