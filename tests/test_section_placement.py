"""Design intent tests for F13–16, independent of a running CATIA session."""
import json
import math
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ai_cad.steering_wheel import section_placement as placement
from ai_cad.steering_wheel import design_parameters as dp
from ai_cad.steering_wheel import section_pair_profiles as pair


class SectionPlacement(unittest.TestCase):
    def setUp(self):
        self.obs = dict(extremes_uv_mm={'12':[-180,96],'6':[184,100],'9':[-190,100]},
                        frame9=[0,0,0,0,1,0,0,0,1])
        self.trials=dict(zip(placement.TRIALS,[-177,100,100,100,0]))

    def test_l1_before_drop_and_rounding(self):
        solution=placement.derive(self.obs,self.trials)
        self.assertEqual(solution['length_mm'],5)
        self.assertEqual(solution['targets_uv_mm'],{'12':[-177,100],'9':[-185,100],'6':[179,100]})
        self.obs['extremes_uv_mm']['12'][0]=-180.2
        other=placement.derive(self.obs,dict(self.trials,seam_drop_mm=1.25))
        self.assertEqual(other['targets_uv_mm']['12'],[-177,98.8])
        self.assertNotEqual(other['targets_uv_mm']['6'][0],179)
        self.assertNotEqual(other['targets_uv_mm']['9'][0],-185)
        for clock,point in other['centers_uv_mm'].items():
            self.assertAlmostEqual(math.dist(self.obs['extremes_uv_mm'][clock],point),other['length_mm'])

    def test_no_silent_center_or_seam_default(self):
        trials={}
        for key,value in self.trials.items():
            with self.assertRaises(ValueError):
                placement.derive(self.obs,trials)
            trials[key]=value
        for key,value in [('center12_u_mm',-190),('center9_v_mm',110),('center6_v_mm',95),
                          ('seam_drop_mm',-1),('seam_drop_mm',100),('center12_v_mm',True),
                          ('center9_v_mm',float('nan'))]:
            with self.assertRaises(ValueError):
                placement.derive(self.obs,{**self.trials,key:value})

    def test_unique_circle_and_new_input(self):
        self.obs['circle12_uv_mm']=[-177,100]
        step=dict(id='section9_profile',operation='section_profile',inputs={'source':'p'},parameters={})
        source=dict(id='section9_offset',output='p')
        record=dict(sha256='a'*64,measurements=dict(placement=self.obs,axis_data=self.obs['frame9']))
        state=dict(flow=dict(steps=[source,step],design_policy=dict(new_input=True)),
                   outputs={'p':record},embedded_trials={},parameters={})
        for key in ('center9_v_mm','center6_v_mm','seam_drop_mm'):
            state['pending_parameter']=dp.missing_trial(state,step)
            self.assertEqual(state['pending_parameter']['parameter'],key)
            dp.validate_embedded(state,{key:self.trials[key]})
            state['embedded_trials'][key]=self.trials[key]
        self.assertIsNone(dp.missing_trial(state,step))
        values,decision=dp.prepare(step,{},state,{'source':record})
        self.assertEqual(values['center_uv_mm'],[-185,100])
        self.assertEqual(decision['section_placement']['source_sha256'],record['sha256'])
        record['measurements']['axis_data']=[0,0,0,0,-1,0,0,0,1]
        with self.assertRaises(ValueError):
            dp.prepare(step,{},state,{'source':record})

    def test_only_position_dimensions_change(self):
        spec9=json.loads(Path(placement.__file__).with_name('section9_profile.json').read_text('utf8'))
        for clock,spec,target in [('9',spec9,[-175,96]),('12',pair._specification('12'),[-171,96]),
                                  ('6',pair._specification('6'),[165,96])]:
            changed=placement.position_spec(spec,clock,target)
            self.assertEqual({a['name'] for a,b in zip(changed['constraints'],spec['constraints']) if a!=b},
                             set(placement.dimension_names(clock)))
            for key in ('reference_measurement','lines'):
                self.assertEqual(changed.get(key),spec.get(key))
            with self.assertRaises(ValueError):
                placement.position_spec(spec,clock,[-target[0],target[1]])

    def test_split_circle_uses_coverage_independent_of_order_and_direction(self):
        doc = Mock()
        doc.GetWorkbench.return_value.GetMeasurable.side_effect = lambda ref: ref
        def arc(lo,hi,y=0):
            edge = Mock(Radius=3.,Length=abs(hi-lo)*3)
            edge.center = [-177,y,96]
            edge.points = [v for angle in (lo,(lo+hi)/2,hi)
                           for v in [-177+3*math.cos(angle),y,96+3*math.sin(angle)]]
            return edge
        def values(edge,method,count):
            return edge.center if method=='GetCenter' else edge.points
        with patch('ai_cad.steering_wheel.rim_guides._topology') as edges, patch(
                'ai_cad.steering_wheel.rim_guides._values',side_effect=values):
            args = doc,Mock(),[0,0,0],[1,0,0],[0,0,1],[-180,96]
            edges.return_value = [arc(4,1),arc(4,math.tau+.5),arc(.5,1)]
            self.obs['circle12_uv_mm'] = placement.circle_center(*args)
            self.assertEqual(self.obs['circle12_uv_mm'],[-177,96])
            self.assertEqual(placement.required(self.obs),['center9_v_mm','center6_v_mm','seam_drop_mm'])
            derived = placement.derive(self.obs,dict(center9_v_mm=100,center6_v_mm=100,seam_drop_mm=0))
            self.assertEqual(derived['length_mm'],3)
            for invalid in ([arc(0,math.pi),arc(math.pi,0)],
                            [arc(0,math.pi),arc(math.pi+.1,math.tau+.1)],
                            [arc(0,math.pi),arc(math.pi,math.tau,1)],
                            [arc(0,math.pi)]):
                edges.return_value = invalid
                self.assertIsNone(placement.circle_center(*args))

    def test_open_edge_and_ambiguous_circle(self):
        doc,curve=Mock(),Mock()
        edge=doc.GetWorkbench.return_value.GetMeasurable.return_value
        edge.Radius,edge.Length=3,6*math.pi
        def measured(obj,method,count):
            if method=='GetCenter':
                return [-177,0,96]
            return [-180,0,96,-174,0,96,-180,0,96]
        with patch('ai_cad.steering_wheel.rim_guides._topology',return_value=[1]) as edges, patch(
                'ai_cad.steering_wheel.rim_guides._values',side_effect=measured):
            args=doc,curve,[0,0,0],[1,0,0],[0,0,1],[-180,96]
            self.assertEqual(placement.circle_center(*args),[-177,96])
            edges.return_value=[1,2]
            self.assertIsNone(placement.circle_center(*args))
            edges.return_value=[1]
            edge.Length=5
            self.assertIsNone(placement.circle_center(*args))
