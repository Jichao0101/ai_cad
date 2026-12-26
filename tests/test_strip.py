"""Rotated analytical strips independent of V5 persistence."""
from dataclasses import replace
from math import dist
import unittest

from ai_cad.bootstrap.strip import validate
from ai_cad.domain.steering_wheel.strip import Permit, Policy
from ai_cad.domain.steering_wheel.retention import evaluate
from tools.transfer.half import PATCHES, SCOPE, point


def surface(key, a, b, v=-5, width=10):
    endpoints = [point(x, y) for x, y in ((a, v), (b, v), (b, v+width), (a, v+width))]
    edges = []
    for i, (p, q) in enumerate(zip(endpoints, endpoints[1:] + endpoints[:1])):
        edges.append(dict(id=key+str(i), kind="free", faces=[key], length_mm=dist(p, q), start_mm=p,
                          middle_mm=[(x+y)/2 for x, y in zip(p, q)], end_mm=q))
    return dict(faces=[dict(id=key, center_mm=point((a+b)/2, v+width/2), area_mm2=(b-a)*width)],
                area_mm2=(b-a)*width, edges=edges)


class StripTests(unittest.TestCase):
    def setUp(self):
        self.policy = Policy(Permit(SCOPE, "edition", "w", "u", "controlled"))
        self.maps = {k: surface(k, *v) for k, v in PATCHES.items()}
        self.rule = self.policy.rule(self.maps, 6.)

    def test_moved_cut(self):
        for length in (6., 9.):
            rule = self.policy.rule(self.maps, length)
            part = surface("s", 30-length, 30)
            self.assertTrue(evaluate(rule, part, "cad.trim_strip")["passed"])
            self.assertEqual(self.policy.terminal(rule, part), "s3")
            for p in self.policy.plane(rule):
                self.assertAlmostEqual(.6*p[0]+.8*p[1]-14, 30-length)
            self.assertTrue(evaluate(rule, surface("s", 0, 30), "cad.extend_strip")["mirror_end_open"])

    def test_parent_validation(self):
        with self.assertRaises(ValueError):
            validate(None, workspace=None, policy=self.policy, args={"surface": "w"}, history=[], parent="cad.trim_strip", role="w")

    def test_prohibited(self):
        for value in (0, True, -1, 25, 30, float("nan")):
            with self.assertRaises(ValueError):
                self.policy.rule(self.maps, value)
        with self.assertRaises(ValueError):
            replace(self.policy, permit=replace(self.policy.permit, spoke="q")).rule(self.maps, 6)
        with self.assertRaises(ValueError):
            replace(self.policy.permit, scope=replace(SCOPE, exceptions=("v",)))

    def test_wrong_side_or_gap(self):
        self.assertFalse(evaluate(self.rule, surface("s", 5, 24), "cad.trim_strip")["passed"])
        self.assertFalse(evaluate(self.rule, surface("s", 1, 30), "cad.extend_strip")["passed"])
        self.assertFalse(evaluate(self.rule, surface("s", 0, 40), "cad.join_strip")["passed"])

    def test_apparent_continuity_without_join(self):
        actual = surface("s", 0, 30)
        self.assertFalse(evaluate(self.rule, actual, "cad.extend_strip")["passed"])
        seam = surface("r", 24, 30)["edges"][3]
        actual["edges"].append(dict(seam, kind="shared", faces=["s", "r"]))
        actual["faces"] = [dict(id="s", area_mm2=240), dict(id="r", area_mm2=60)]
        self.assertTrue(evaluate(self.rule, actual, "cad.extend_strip")["passed"])
        actual["edges"][-1]["faces"] = ["s", "unknown"]
        self.assertFalse(evaluate(self.rule, actual, "cad.extend_strip")["passed"])

    def test_geometry_change(self):
        self.maps["w"]["faces"][0]["area_mm2"] += 2
        with self.assertRaises(ValueError):
            self.policy.rule(self.maps, 6.)
