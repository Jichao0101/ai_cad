from math import dist
from unittest import TestCase
from unittest.mock import patch

from ai_cad.domain.steering_wheel.rim_placement import position
from tools.transfer.associativity import COMPARISON, ROUTE, plan


class TestPlacement(TestCase):
    def setUp(self):
        self.data = dict(passed=True, center12=dict(status="inconsistent"),
                         extrema={k: dict(uv_mm=[x, 15.]) for k, x in
                                  (("twelve", -20.), ("nine", -22.), ("six", 19.))})
        self.explicit = dict(twelve_u=-15, twelve_v=15, nine_height=18, six_height=15, seam_drop=.25)

    def test_distance_before_shift(self):
        result = position(self.data, self.explicit)
        for k, uv in result["centers_uv_mm"].items():
            self.assertAlmostEqual(dist(uv, self.data["extrema"][k]["uv_mm"]), 5.)
        self.assertEqual(result["targets_uv_mm"], dict(twelve=[-15, 14.8], nine=[-18, 17.8], six=[14, 14.8]))

    def test_measured_center_cannot_be_replaced(self):
        self.data["center12"] = dict(status="ellipse", center_uv_mm=[-15, 15], l1_mm=5, method="samples")
        with self.assertRaises(ValueError):
            position(self.data, self.explicit)
        r = position(self.data, dict(nine_height=15, six_height=15, seam_drop=0))
        self.assertEqual(r["origin"], "samples")

    def test_missing_or_infeasible(self):
        for changes in (dict(nine_height=20), dict(seam_drop=-1), dict(six_height=False), dict(twelve_u=0)):
            with self.assertRaises(ValueError):
                position(self.data, self.explicit | changes)
        for key in self.explicit:
            with self.assertRaises(ValueError):
                position(self.data, {k:v for k,v in self.explicit.items() if k != key})

    def test_open_section_cannot_be_overridden(self):
        self.data["center12"]["status"] = "open"
        with self.assertRaises(ValueError):
            position(self.data, self.explicit)

    def test_explicit_comparison_plan(self):
        with patch("tools.transfer.associativity.decide", return_value={"plan": []}):
            steps = plan({}, route=ROUTE, placement=True)["plan"]
        self.assertEqual(steps[-1]["args"]["parent"]["from"], "sections")
        for k in COMPARISON:
            self.assertEqual(steps[-1]["args"][k], {"parameter": k})
