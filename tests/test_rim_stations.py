from unittest import TestCase

from ai_cad.domain.steering_wheel.rim_stations import crossing, locate, projection


class Stations(TestCase):
    def test_travel_follows_slope(self):
        fast = crossing(0., lambda length: length)
        slow = crossing(-.0005, lambda length: length*.1-.0005)
        self.assertGreater(slow["length_mm"], fast["length_mm"])
        self.assertGreater(slow["trace"][-2][1], 0)

    def test_tangent_wrong_side_and_unbounded(self):
        for fn in (lambda x: 0, lambda x: -x, lambda x: x*5, lambda x: x*1e-10):
            with self.assertRaises(ValueError):
                crossing(0, fn)
        with self.assertRaises(ValueError):
            crossing(-.1, lambda x: x)

    def test_radii(self):
        for name, xyz in (("twelve", [-3, 0, 4]), ("nine", [0, -3, 5]), ("six", [3, 0, 2])):
            self.assertEqual(projection(name, xyz), (0, 3))

    def test_station_is_not_a_prescribed_ratio(self):
        for name, target in (("nine", .41), ("nine", .64), ("six", .00004), ("twelve", .0001)):
            self.assertAlmostEqual(locate(100, name, lambda x: 50*(x-target)), target)

    def test_missing_or_folded(self):
        for fn in (lambda x: x+.1, lambda x: (x-.5)**2, lambda x: 1-2*x, lambda x: 200*(x-.5)):
            with self.assertRaises(ValueError):
                locate(100, "nine", fn)
