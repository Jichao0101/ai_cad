from dataclasses import replace
from math import dist
import unittest

from ai_cad.domain.steering_wheel.half import infer, observe
from tools.transfer.half import SCOPE, PATCHES, point, check


def patch(role, a, b, v, width, split=False):
    corners = [(a, v), (b, v), (b, v+width), (a, v+width)]
    if split:
        corners.insert(2, (b, v+width/2))
        corners.append((a, v+width/2))
    edges = []
    for i, ((x, y), (z, w)) in enumerate(zip(corners, corners[1:]+corners[:1])):
        start, end = point(x, y), point(z, w)
        edges.append(dict(id=role+str(i), kind="free", faces=[role], length_mm=dist(start, end),
                          start_mm=start, end_mm=end, middle_mm=point((x+z)/2, (y+w)/2)))
    return dict(faces=[dict(id=role, center_mm=point((a+b)/2, v+width/2))], edges=edges)


class HalfTests(unittest.TestCase):
    def setUp(self):
        self.rows = {k: patch(k, *v) for k, v in PATCHES.items()}

    def test_order_and_direction(self):
        self.rows["w"]["edges"].reverse()
        check(infer(replace(SCOPE, candidates=tuple(reversed(SCOPE.candidates))), self.rows))
        reverse = replace(SCOPE, datum_pairs=(("r1", "l1"), ("r2", "l2")))
        self.assertEqual(infer(reverse, self.rows)["left"]["spoke"], "q")

    def test_evidence(self):
        for scope, reason in [(replace(SCOPE, exceptions=None), "exceptions_unspecified"),
                              (replace(SCOPE, exceptions=("q",)), "asymmetric_exception"),
                              (replace(SCOPE, datum_pairs=SCOPE.datum_pairs[:1]), "insufficient_direction_evidence")]:
            self.assertEqual(infer(scope, self.rows), {"decision": "review", "reason": reason})
        self.rows.update(l2=self.rows["l1"], r2=self.rows["r1"])
        self.assertEqual(infer(SCOPE, self.rows)["reason"], "dependent_datums")

    def test_ambiguous_boundary(self):
        for key in SCOPE.candidates:
            self.rows[key] = patch(key, *PATCHES[key], split=True)
        self.assertEqual(infer(SCOPE, self.rows)["reason"], "ambiguous_interface")

    def test_side_and_mirror(self):
        self.rows["w"] = patch("w", -2, 30, -5, 10)
        self.assertEqual(infer(SCOPE, self.rows)["reason"], "straddles_plane")
        self.rows["w"] = patch("w", 6, 30, -5, 10)
        self.assertEqual(infer(SCOPE, self.rows)["reason"], "uncertain_mirror_pair")

    def test_context(self):
        history = []
        args = {"input_version": "a", "_context": {"document": "sheet", "observations": history}}

        def run():
            return observe(args, scope=SCOPE, edition="k")

        self.assertEqual(run()["reason"], "missing_interface_rule")
        history.append(dict(tool="knowledge.lookup", args=dict(topic="foam.interface"),
                            result=dict(edition="k", selected=["cut"], decision="resolved",
                                        conclusion="inner_spoke_outer_rim",
                                        sources=[dict(key="cut", requires=[], checks=[])])))
        for i, (key, row) in enumerate(self.rows.items()):
            history.append(dict(tool="cad.topology", args=dict(surface=key),
                                result=dict(row, status="observed", version="a", document="sheet",
                                            frame="part_absolute", roles=[key], bindings=[dict(indices=[i])])))
        check(run())
        history[-1]["result"]["bindings"] = history[1]["result"]["bindings"]
        self.assertEqual(run()["status"], "unavailable")
        history[-1]["result"].update(bindings=[dict(indices=[99])], version="b")
        self.assertEqual(run()["status"], "unavailable")
