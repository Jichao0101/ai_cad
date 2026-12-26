from unittest import TestCase

from ai_cad.operators.geometry.local_frame import assess, expected_axes, line_extent


class LocalFrameTests(TestCase):
    def setUp(self):
        self.o = [1, 7, 2]
        self.seed = [5, 1, 2]
        self.y = [0, 1, 0]
        self.column = [-1, 0, 0]
        self.args = self.o, self.seed, self.y, self.column
        self.axes = ([0, 0, -1], self.y, [1, 0, 0])

    def test_column_sense_and_translation(self):
        self.assertEqual(expected_axes(*self.args), self.axes)
        self.assertTrue(assess(*self.args, self.o, self.axes)["passed"])
        self.assertEqual(line_extent(self.seed, [4, 7, 8], self.y, 6), 6)

    def test_reject_stale_and_opposite_seed(self):
        for seed, radius in ((self.seed, 3), ([5, 13, 2], 6)):
            with self.assertRaises(ValueError):
                line_extent(seed, self.o, self.y, radius)

    def test_ambiguous_height_or_column(self):
        for seed, column in (([1, 1, 2], self.column), (self.seed, self.y)):
            with self.assertRaises(ValueError):
                expected_axes(self.o, seed, self.y, column)

    def test_mirrored_skewed_or_shifted(self):
        for x in ([0, 0, 1], [.01, 0, -1], [0, 0, -2]):
            self.assertFalse(assess(*self.args, self.o, (x, *self.axes[1:]))["passed"])
        self.assertFalse(assess(*self.args, [1.001, 7, 2], self.axes)["passed"])
