"""阶段实体到 A 面的测量与 DS 判定隔离。"""
import unittest
from unittest.mock import Mock,patch

from ai_cad.steering_wheel import checks,clearance
from ai_cad.engineering_report import render_html
from clients.plugin_panel import report_text


def pair(distance):
    return dict(minimum_distance_mm=distance,first_point_mm=[0,0,0],second_point_mm=[distance,0,0])


class RimClearance(unittest.TestCase):
    def setUp(self):
        self.parts={'RimXOZSplit':dict(pair(3),volume_mm3=10),
                    'RimXOZMirror':dict(pair(4),volume_mm3=10)}
        self.data=dict(pair(3),status='measured',scope='whole_rim_body_to_input_surface',
                       partition=dict(status='measured',parts=self.parts))
        self.record=dict(sha256='asset',file='rim.CATPart',
                         measurements=dict(volume_mm3=20,reopened_verified=True,rim_clearance=self.data))
        self.step=dict(id='rim_finish',operation='rim_finish',output='out')
        self.state=dict(run_id='rim',revision=1,flow=dict(engineering_checks=['Q04','Q05'],steps=[self.step]),
                        outputs={'out':self.record})

    def test_report_keeps_stage_and_increments_separate(self):
        report=checks.engineering_report(self.state)
        self.assertEqual([r['actual_mm'] for r in report['observations']],[3,3,4])
        self.assertTrue(all(r['status']=='pending' for r in report['observations']))
        self.assertEqual(report['passed'],0)
        self.assertEqual(report['failed'],0)
        for text in [render_html(report,'audit.json'),report_text([report])]:
            self.assertIn('镜像半圈到 A 面',text)
            self.assertIn('A 面最近点',text)
            self.assertNotIn('开关包络最近点',text)

    def test_incomplete_partition_keeps_whole_result(self):
        for change in (dict(volume_mm3=20),pair(2),dict(first_point_mm=[5,5,5])):
            self.parts['RimXOZMirror']=dict(pair(4),volume_mm3=10)
            self.parts['RimXOZMirror'].update(change)
            rows=list(clearance.rim_observations(self.step,self.record))
            self.assertEqual([r['status'] for r in rows],['pending','not_executed'])
            self.assertEqual(rows[0]['actual_mm'],3)
        self.parts.pop('RimXOZMirror')
        self.assertEqual(list(clearance.rim_observations(self.step,self.record))[-1]['status'],'not_executed')

    def test_missing_and_inconsistent_readback(self):
        for change in (dict(status='not_executed'),dict(first_point_mm=[9,0,0]),dict(scope='last_feature')):
            data=dict(self.data,**change)
            self.record['measurements']['rim_clearance']=data
            row,=list(clearance.rim_observations(self.step,self.record))
            self.assertEqual(row['status'],'not_executed')
            self.assertNotIn('actual_mm',row)
        self.record['measurements'].update(reopened_verified=False,rim_clearance=self.data)
        self.assertEqual(list(clearance.rim_observations(self.step,self.record))[0]['status'],'not_executed')

    def test_whole_body_and_zero_contact(self):
        doc=Mock()
        with patch.object(clearance,'measure_open',side_effect=[pair(0),RuntimeError('no partition')]) as measure, patch.object(
                clearance,'resolve_object',return_value=Mock()):
            value=clearance.rim_clearance(doc,'rim_finish',20)
        docs,paths=measure.call_args_list[0].args
        self.assertEqual(docs,(doc,doc))
        self.assertEqual(paths[0],[dict(collection='Bodies',name='B40_Rim')])
        self.assertEqual(paths[1][-1]['name'],'A面')
        self.record['measurements']['rim_clearance']=value
        whole,missing=list(clearance.rim_observations(self.step,self.record))
        self.assertIn('接触和穿透',whole['reason'])
        self.assertEqual(missing['status'],'not_executed')
        with patch.object(clearance,'measure_open',side_effect=ValueError('missing face')):
            self.assertEqual(clearance.rim_clearance(doc,'rim_finish',20)['status'],'not_executed')
