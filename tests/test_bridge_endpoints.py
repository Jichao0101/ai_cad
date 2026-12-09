"""填充与封口的几何来自本次关联点，不从原样件坐标恢复。"""
import unittest
from unittest.mock import MagicMock, patch
from ai_cad.steering_wheel import reference_spoke_bridges as bridges


class CurrentEndpointTests(unittest.TestCase):
    def setUp(self):
        self.doc = MagicMock()
        self.group = MagicMock()
        self.group.HybridShapes.Item.return_value.Name = 'current anchor'
        self.spec = {'splines':[{'name':'Spline1','points':[
            {'body':'rim','position_mm':[999,999,999]},
            {'body':'middle','position_mm':[-999,-999,-999]}]}]}

    def test_reads_current_anchors_for_both_bodies(self):
        with patch('ai_cad.steering_wheel.native_datum._values', side_effect=[[1,2,3],[4,5,6]]):
            result = bridges._current_endpoints(self.doc,self.group,self.spec)
        self.assertEqual(result,{('Spline1','rim'):[1,2,3],('Spline1','middle'):[4,5,6]})
        self.assertEqual([c.args[0] for c in self.group.HybridShapes.Item.call_args_list],
                         ['Spline1关联端点1','Spline1关联端点2'])

    def test_stale_point_cannot_fall_back_to_reference_coordinates(self):
        self.doc.Part.IsUpToDate.return_value = False
        with self.assertRaisesRegex(ValueError,'not up to date'):
            bridges._current_endpoints(self.doc,self.group,self.spec)

    def test_missing_point_cannot_fall_back_to_reference_coordinates(self):
        self.group.HybridShapes.Item.side_effect = ValueError('missing current point')
        with self.assertRaisesRegex(ValueError,'missing current point'):
            bridges._current_endpoints(self.doc,self.group,self.spec)
