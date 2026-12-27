from unittest import TestCase

from tools.evaluation.multi import admissible_pairs, audit_chain, prepare, uncovered


def edge(x, length=4):
    return dict(kind="free", id=str(x), length_mm=length, start_mm=[x,0,0],
                end_mm=[x,length,0], middle_mm=[x,length/2,0])


class TestMulti(TestCase):
    def test_expose_all_directions_and_exclude_wrong_span(self):
        rows = {"A":dict(edges=[edge(2)]), "current":dict(edges=[edge(8)]),
                "C":dict(edges=[edge(17,2)])}
        self.assertEqual(admissible_pairs(rows), ["E1(A X=2)→E2(current X=8)","E2(current X=8)→E1(A X=2)"])
        request = prepare(dict(tool="bridge",first=2,second="E1"),rows)
        self.assertEqual(request["first"], (None,"8"))
        self.assertEqual(request["second"], ("A","2"))
        with self.assertRaises(ValueError):
            prepare(dict(tool="sweep",first=1,second=3),rows)

    def test_recovery_requires_real_failed_control(self):
        final = dict(artifact="b", parent=None, failed=False, reply=dict(tool="bridge"))
        with self.assertRaises(ValueError):
            audit_chain([dict(failed=True),final],True)
        failed = dict(artifact="a", parent=None, failed=True, reply=dict(tool="sweep"))
        self.assertEqual(audit_chain([failed,final],True),"b")
        with self.assertRaises(ValueError):
            audit_chain([failed,dict(final,parent="a")],True)
        with self.assertRaises(ValueError):
            audit_chain([failed,dict(final,reply=dict(tool="sweep"))],True)

    def test_measure_all_gaps_without_selecting_one(self):
        def band(a,b):
            return dict(edges=[dict(start_mm=[a,0,7],middle_mm=[a,-9.5,7],end_mm=[b,-19,7])])
        rows = dict(a=band(0,4),b=band(9,13),c=band(18,22),current=band(0,7))
        self.assertEqual(uncovered(rows),[[7,9],[13,18]])

    def test_perimeter_comparison_matches_reversed_edges(self):
        from tools.evaluation.perimeter import deviation
        original = [edge(x) for x in range(4)]
        other = [dict(e, start_mm=e["end_mm"],end_mm=e["start_mm"]) for e in reversed(original)]
        self.assertEqual(deviation(original,other)["max_sample_mm"],0)
        other[0]["middle_mm"] = [3,2,0.5]
        self.assertEqual(deviation(original,other)["max_sample_mm"],0.5)
        self.assertEqual(deviation(original,other[:-1]),dict(edge_count=3))

    def test_preview_keeps_all_incident_edges_and_intervals(self):
        from tools.evaluation.multi import preview
        def band(a,b):
            return dict(center_mm=[(a+b)/2,-9.5,7],edges=[
                dict(kind="free",start_mm=[x,0,7],middle_mm=[x,-9.5,7],end_mm=[x,-19,7])
                for x in (a,b)])
        data = preview(dict(a=band(1,3),b=band(7,8),current=band(20,26)))
        self.assertEqual(data["gaps"],[dict(x=[3,7],left=["E2"],right=["E3"]),
                                       dict(x=[8,20],left=["E4"],right=["E5"])])
        self.assertTrue(data["intersects_cut"])
        self.assertEqual(data["extended_x_15_18"]["E2"],[[1,18],[1,21]])
