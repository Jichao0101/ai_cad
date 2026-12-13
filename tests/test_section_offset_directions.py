"""局部方向试算只决定 CAD 构造符号，工程目标独立判定。"""
import unittest
from unittest.mock import Mock, patch

from ai_cad.steering_wheel import section_pair_offsets as offsets, section_pair_profiles as profiles
from ai_cad.steering_wheel import checks
from ai_cad.engineering_report import design_lines


class OffsetDirections(unittest.TestCase):
    def setUp(self):
        self.params = dict(clock='12',axis_path=[{}],
                           wrap_layers_mm=dict(leather=1.2,mat=2.,foam=3.))
        self.rows = dict(status='measured',curves=[
            dict(status='measured',source=f'Section12Source{i}',minimum_distance_mm=6.2,
                 side='away' if i in (2,4) else 'toward') for i in range(1,6)])
        self.frame = [0,0,0,1,0,0,0,1,0]

    def test_new_input_binds_reopened_placement_before_09(self):
        from ai_cad.steering_wheel import design_parameters as dp
        from ai_cad.steering_wheel.runtime import read
        from pathlib import Path
        definition=read(Path(dp.__file__).parent/'workflows/reference_generated_armature_flow.json')
        definition['design_policy']=dict(new_input=True)
        step=definition['steps'][8]
        record=dict(sha256='b'*64,measurements=dict(reopened_verified=True),
                    design_decision=dict(section_placement=dict(
                        observation={'frame9':[0,0,0,0,1,0,0,0,1]},targets_uv_mm={'12':[-155,92]})))
        names={'section12_'+k+'_mm':v for k,v in self.params['wrap_layers_mm'].items()}
        state=dict(flow=definition,outputs={'section9_profile_part':record},parameters=names,
                   parameter_sources={key:'explicit_trial' for key in names})
        values,decision=dp.prepare(step,self.params,state,{})
        self.assertEqual(values['direction_target']['center_uv_mm'],[-155,92])
        self.assertEqual(values['direction_target']['placement_sha256'],record['sha256'])
        self.assertIsNone(decision['derived']['value_mm'])
        record['measurements']['reopened_verified']=False
        with self.assertRaises(ValueError):
            dp.prepare(step,self.params,state,{})

    def test_independent_flips_cannot_rewrite_check_targets(self):
        signs = offsets.choose_signs(self.rows,6.2)
        self.assertEqual(signs,[-1,1,-1,1,-1])
        signed = offsets.validate(self.params,signs=signs)
        self.assertEqual(signed,[-6.2,6.2,-6.2,6.2,-6.2])
        self.params['wrap_layers_mm']['foam']=3.5
        self.assertEqual(offsets.validate(self.params,signs=signs),[-6.7,6.7,-6.7,6.7,-6.7])
        step = dict(id='section12_offsets',operation='section_pair_offsets',engineering_rules=['Q04.signed_offsets'])
        results = checks.evaluate(step,dict(q04_measurement=dict(signed_offsets_mm=signed)))
        self.assertEqual([r['passed'] for r in results],[True,False,True,False,False])
        with self.assertRaises(ValueError):
            offsets.validate(dict(clock='6',axis_path=[{}],offsets_mm=signed),signs=signs)

    def test_ambiguous_missing_or_inconsistent_pairs_stop(self):
        for change in [dict(side='ambiguous'),dict(source='Section12Source3'),
                       dict(status='not_executed'),dict(minimum_distance_mm=0),
                       dict(minimum_distance_mm=float('nan'))]:
            row = dict(self.rows['curves'][0],**change)
            with self.assertRaises(ValueError):
                offsets.choose_signs(dict(self.rows,curves=[row,*self.rows['curves'][1:]]),6.2)
        with self.assertRaises(ValueError):
            offsets.choose_signs(dict(self.rows,curves=self.rows['curves'][:-1]),6.2)

    def test_must_remeasure_after_selection(self):
        target = dict(frame=self.frame,center_uv_mm=[-166,97])
        measurements = dict(frame=self.frame,curves=[],
                            q04_measurement=dict(configuration=dict(total_mm=6.2)))
        with patch.object(profiles,'observe_offset_sides',return_value=self.rows):
            with self.assertRaisesRegex(ValueError,'未朝向'):
                offsets.center_sides(Mock(),measurements,target,verify=True)
            with self.assertRaisesRegex(ValueError,'轴系'):
                offsets.center_sides(Mock(),measurements,dict(target,frame=[1]*9),verify=False)
            for row in self.rows['curves']:
                row['side']='toward'
            offsets.center_sides(Mock(),measurements,target,verify=True)

    def test_local_center_scope_separate_from_full_polygon(self):
        args = (1,[0,0,0],[0,1,0],self.frame)
        self.assertEqual(profiles.local_profile_side(*args,[[1,2]],center_only=True)['side'],'toward')
        self.assertEqual(profiles.local_profile_side(*args,[[1,0]],center_only=True)['side'],'ambiguous')
        with self.assertRaises(ValueError):
            profiles.local_profile_side(*args,[[1,2]])
        vertices = [[1,2],[2,3],[3,-1]]
        self.assertEqual(profiles.local_profile_side(*args,vertices)['side'],'ambiguous')

    def test_report_does_not_infer_direction_from_last_sign(self):
        rule = dict(rule='sum_layers_center_trial',target='section12_offsets_mm',
                    operands_mm=self.params['wrap_layers_mm'],value_mm=None)
        self.assertIn('等待',''.join(design_lines([dict(derived=rule)])))
        rule['value_mm']=[-6.2]*5
        text=''.join(design_lines([dict(derived=rule)]))
        self.assertIn('= 6.2 mm',text)
        self.assertIn('本件截面中心',text)
        self.assertNotIn('按样件方向',text)
