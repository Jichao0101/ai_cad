import copy
from unittest import TestCase

from tools.evaluation.statistics import aggregate


class CampaignStatisticsTests(TestCase):
    def setUp(self):
        self.spec = {"model": {"mode": "local"}, "cases": [], "releases": []}
        self.batches = []
        for n, origin in enumerate(("synthetic", "paired", "history")):
            key = str(n)
            self.spec["cases"].append(dict(case_id=key, source=origin, project=key, partition="development"))
            self.spec["releases"].append(dict(case_id=key, input_hash="input"+key))
            base = dict(case=key, input_version="input"+key)
            common = dict(project=key, pin="version")
            row = dict(base, run="task"+key, source=origin, elapsed_seconds=10+n, observation_complete=True,
                       geometry=dict(version="input"+key, assessment="candidate", loops=[dict(edges=["a"])]),
                       inspection=dict(decision="defect", edges=["a"], rules=["rule"]))
            summary = dict(common, decision="local", partition="development", cases=[row])
            labels = dict(common, cases=[dict(base, review_ref="fixture", regions=[
                dict(id="gap", label="defect", category="gap", edges=["a"], editable=True),
                dict(id="ok", label="healthy", category="gap", edges=[], editable=False)])])
            changes = dict(common, cases=[dict(base, run=row["run"], checked=["gap","ok"], changed=["gap"],
                                               evidence="fixture")])
            logs = dict(common, cases=[dict(base, run=row["run"], review_ref="observer", events=[])])
            self.batches.append((summary, labels, changes, logs))

    def report(self):
        return aggregate(self.spec, "version", "development", self.batches)

    def test_missing_project_repeated_category_and_misrepair(self):
        self.batches.pop()
        self.batches[1][2]["cases"][0]["changed"].append("ok")
        report = self.report()
        totals = report["overall"]
        self.assertEqual([totals[k] for k in ("total","passed","failed","pending","timed","seconds")],
                         [3,1,1,1,2,21])
        self.assertEqual(report["by_category"]["gap"]["total"], 2)
        self.assertEqual(report["by_source"]["history"]["pending"], 1)
        self.assertEqual(report["wrong_repairs"], [dict(case="1", region="ok")])
        self.assertIsNone(report["by_project"]["2"]["seconds"])
        self.assertEqual(report["engineering_acceptance"], "not_evaluated")

    def test_separate_confirmation_clarification_and_direct_selection(self):
        for batch, kind in zip(self.batches, ("stage_confirmation", "business_clarification", "geometry_selection")):
            batch[3]["cases"][0]["events"] = [dict(kind=kind, reason="review")]
        report = self.report()
        self.assertEqual(report["directed_cases"], ["2"])
        self.assertEqual(report["by_assistance"]["no_answer_supplied"]["total"], 2)
        self.assertEqual(len(report["overall"]["interventions"]), 3)

    def test_missing_logs_and_evaluation_remain_unresolved(self):
        self.batches[0] = (self.batches[0][0], None, None, None)
        report = self.report()
        self.assertEqual(report["overall"]["unrecorded"], 1)
        self.assertEqual(report["cases"][0]["status"], "pending")

    def test_reject_mixed_versions_duplicate_projects_and_wrong_logs(self):
        original = copy.deepcopy(self.batches)
        for index, field, value in ((0, "pin", "other"), (0, "partition", "holdout"),
                                    (3, "project", "foreign")):
            self.batches = copy.deepcopy(original)
            self.batches[0][index][field] = value
            with self.assertRaises(ValueError):
                self.report()
        self.batches = original + original
        with self.assertRaises(ValueError):
            self.report()
        self.batches = original
        self.batches[0][3]["cases"][0]["run"] = "wrong"
        with self.assertRaises(ValueError):
            self.report()
