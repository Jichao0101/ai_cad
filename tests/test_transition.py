from unittest import TestCase
from unittest.mock import Mock

from ai_cad.operators.geometry.transition import preview
from ai_cad.workflow.nodes.patch import guided
from ai_cad.backends.catia.construction import SurfaceOperations


class Transition(TestCase):
    def test_constraints_checked_before_cad(self):
        for settings in (([1,3],[1,1],[1,1]),([1,2],[1,0],[1,1]),([1,1],[1,1],[0,1])):
            with self.assertRaises(ValueError):
                SurfaceOperations.blend(None,None,None,*settings)

    def test_multi_piece_shares_one_middle_curve(self):
        ops=Mock()
        ops.rails.return_value=-1
        guided(ops,"a","b",.4,2)
        self.assertEqual(ops.loft.call_count,2)
        a,b=ops.loft.call_args_list
        self.assertEqual(a.args[0][-1],b.args[0][0])
        ops.stitch.assert_called_once_with(["sheet0","sheet1"])
        with self.assertRaises(ValueError):
            guided(ops,"a","b",0,1)

    def test_curved_preview_reverses_stations_and_flags_fold(self):
        def rows(y):
            return [dict(position_mm=[x,y,0],normal=[0,0,1],tangent=[1,0,0]) for x in range(4)]
        a,b=rows(0),rows(10)
        result=preview(a,b[::-1],[1,1])
        self.assertEqual(result["max_bulge_mm"],0.)
        self.assertLess(preview(a,b,[5,5])["min_progress"],0)
        for r in b:
            r["normal"]=[0,.6,.8]
        self.assertGreater(preview(a,b,[1,1])["max_bulge_mm"],0.)
        with self.assertRaises(ValueError):
            preview(a,a,[1,1])
