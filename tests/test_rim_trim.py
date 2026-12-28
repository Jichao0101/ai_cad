from unittest import TestCase

from ai_cad.domain.steering_wheel.rim_trim import intervals, ratios
from ai_cad.workflow.graphs.build_rim import steps as rim_steps


class ContinuousTrim(TestCase):
    def test_measured_stations_not_midpoint(self):
        cuts = intervals(100, .0002, 47, 99.9997)
        self.assertAlmostEqual(cuts["twelve"][0], 15.0002)
        self.assertEqual(cuts["nine"], (27, 67))
        self.assertAlmostEqual(ratios("six", cuts["six"], 100)[0], .150003)

    def test_scale_and_slight_overtravel(self):
        cuts = intervals(200, -.0005, 100, 200.0005)
        self.assertAlmostEqual(cuts["twelve"][0], 29.9995)
        self.assertEqual(cuts["nine"], (60, 140))
        self.assertAlmostEqual(cuts["six"][0], 170.0005)

    def test_ambiguous_or_missing_bridge(self):
        for nine in (35, 65, 19, 90, float("nan")):
            with self.assertRaises(ValueError):
                intervals(100, 0, nine, 100)

    def test_trial_dependencies(self):
        steps = list(rim_steps())
        self.assertEqual(steps[0]["args"]["parent"]["from"], "offset")
        self.assertEqual(steps[-2]["tool"], "cad.rim_trim")
        self.assertEqual(steps[-1]["tool"], "cad.rim_sections")
        for prev, step in zip(steps, steps[1:]):
            self.assertEqual(step["args"]["parent"]["from"], prev["id"])
