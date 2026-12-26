from unittest import TestCase
from unittest.mock import patch

from ai_cad.operators.geometry.offset import invert
from ai_cad.domain.steering_wheel.material_stack import side, thickness
from tools.transfer.associativity import ROUTE, plan


class TwelveOffsets(TestCase):
    def test_stack_is_scoped_and_complete(self):
        layers = dict(leather=1.2, mat=2., foam=3.)
        self.assertEqual(thickness(layers), 6.2)
        self.assertEqual(thickness(dict(layers, foam=3.5)), 6.7)
        for invalid in (dict(foam=3.), dict(layers, leather=False), dict(layers, mat=0), dict(layers, extra=3)):
            with self.assertRaises(ValueError):
                thickness(invalid)

    def test_reversal_toggles_command(self):
        samples = [1,0,0, 2,0,0, 3,0,0]
        self.assertFalse(invert(samples, [0,1,0], [2,0,10]))
        self.assertTrue(invert(samples[6:]+samples[3:6]+samples[:3], [0,1,0], [2,0,10]))
        self.assertTrue(invert(samples, [0,-1,0], [2,0,10]))

    def test_distance_alone_is_inadequate(self):
        pair = dict(first_mm=[0,0,0], second_mm=[0,0,6.2], minimum_mm=6.2)
        self.assertTrue(side(pair, [0,0,10], 6.2)["toward"])
        self.assertFalse(side(pair, [0,0,-10], 6.2)["toward"])
        for target, total in (([0,0,3],6.2), ([0,0,10],6.7), ([1,0,0],6.2)):
            with self.assertRaises(ValueError):
                side(pair, target, total)

    def test_material_task_uses_only_parameter_references(self):
        with patch("tools.transfer.associativity.decide", return_value={"plan": []}):
            steps = plan({}, route=ROUTE, placement=True, sources=True, material=True)["plan"]
        self.assertEqual(steps[-1]["args"]["parent"]["from"], "sources")
        for k in ("leather", "mat", "foam"):
            self.assertEqual(steps[-1]["args"][k], {"parameter": k})
