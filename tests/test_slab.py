from dataclasses import replace
from unittest import TestCase

from ai_cad.operators.geometry.slab import Slab


class SlabTests(TestCase):
    def setUp(self):
        self.rule = Slab("skin", "test", "v", (0., 1., 0.), 35., 40., 10., .001, True, ())
        self.frame = dict(origin=[70, 35, 8], tangent=[1, 0, 0], axis=[0, 0, 1])
        self.solid = dict(volume_mm3=2000, area_mm2=2050, center_mm=[70, 35, 9.25],
                          vertices_mm=[[x, y, z] for x in (65, 75) for y in (-5, 75) for z in (8, 10.5)],
                          minimum_mm=2.5, top_mm=2.5, bottom_mm=0., internal_end_faces=0)

    def test_scope(self):
        for options in (dict(exceptions=None), dict(exceptions=("switch",)), dict(width=0),
                        dict(normal=(0, 0, 0)), dict(tolerance=-1)):
            with self.assertRaises(ValueError):
                replace(self.rule, **options)

    def test_mirror(self):
        def valid(**changes):
            return all(self.rule.verify(dict(self.solid, **changes), self.frame, 2.5, True).values())
        self.assertTrue(valid())
        for changes in (dict(center_mm=[70, 36, 9.25]), dict(internal_end_faces=1),
                        dict(minimum_mm=2.4), dict(area_mm2=2100), dict(volume_mm3=1000),
                        dict(bottom_mm=1), dict(top_mm=1)):
            self.assertFalse(valid(**changes))

    def test_open_end(self):
        edge = dict(start_mm=[65, 35, 8], middle_mm=[70, 35, 8], end_mm=[75, 35, 8],
                    length_mm=10, kind="free")
        skin = dict(frame="part_absolute", edges=[edge], faces=[dict(area_mm2=400)])
        far = dict(edge, start_mm=[65, 75, 8], middle_mm=[70, 75, 8], end_mm=[75, 75, 8])
        self.assertEqual(self.rule.frame(dict(skin, edges=[edge, far])), self.frame)
        with self.assertRaises(ValueError):
            self.rule.frame(skin)
        with self.assertRaises(ValueError):
            self.rule.frame(dict(skin, edges=[edge, edge, far]))
        with self.assertRaises(ValueError):
            self.rule.frame(dict(skin, edges=[dict(edge, kind="shared")]))
