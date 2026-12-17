"""正式新件在执行 CAD 之前按来源隔离，样件只用于演示。"""
import copy
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai_cad.steering_wheel import design_parameters as dp, runtime, flow


class DesignSources(unittest.TestCase):
    def setUp(self):
        self.definition = json.loads(Path(dp.__file__).with_name('workflows').joinpath(
            'reference_generated_armature_flow.json').read_text('utf8'))
        self.steps = self.definition['steps']
        self.definition['design_policy'] = {}

    def test_width_is_a_single_design_input_and_rebuild_starts_at_profile(self):
        from ai_cad.steering_wheel import flow
        d=self.definition
        for width in (60.,65.,62.5):
            params=runtime.validated_values(d,{'baffle_width_mm':width})
            for step in self.steps[16:18]:
                self.assertEqual(flow.resolve(step['parameters'],params)['width_mm'],width)
            self.assertNotIn('baffle_width_mm',self.steps[19]['parameters'])
        plan=flow.rebuild_plan(d,{'baffle_width_mm'},[s['id'] for s in self.steps])
        self.assertEqual(plan['retained'],[s['id'] for s in self.steps[:16]])
        self.assertEqual(plan['execute'],[s['id'] for s in self.steps[16:]])

    def test_design_readback_is_independent_of_reference_dimensions(self):
        from ai_cad.steering_wheel import checks
        design={'baffle_thickness_mm':9.,'section12_leather_mm':1.,
                'section12_mat_mm':2.,'section12_foam_mm':4.}
        for width,ok in ((9.,True),(8.4,False)):
            result=checks.evaluate(dict(operation='reference_baffle_solid',
                engineering_rules=['Q06.baffle_thickness']),dict(q06_measurement=dict(
                technical_consistency=True,status='measured',cap_separation_mm=width)),design)
            self.assertEqual(result[0]['passed'],ok)
        measured=dict(signed_offsets_mm=[7.,-7.,7.,-7.,7.],
                      direction_search={'selected_signs':[1,-1,1,-1,1]})
        rules=checks.evaluate(dict(engineering_rules=['Q04.signed_offsets']),
                              dict(q04_measurement=measured),design)
        self.assertTrue(all(r['passed'] for r in rules))
        measured['signed_offsets_mm'][0]=-7.
        self.assertFalse(checks.evaluate(dict(engineering_rules=['Q04.signed_offsets']),
                          dict(q04_measurement=measured),design)[0]['passed'])

    def test_engineering_trial_discloses_methods_and_records_signed_fallback(self):
        self.definition['design_policy']['engineering_trial'] = True
        for i in (10,16,17,18,19,20):
            step = self.steps[i]
            self.assertIsNone(dp.source_issue(self.definition,step))
            self.assertTrue(dp.trial_notice(self.definition,step)['method'])
        state = dict(flow=self.definition, parameter_sources={}, embedded_trials={})
        for i in range(1,6):
            key = f'section6_signed_{i}'
            self.assertEqual(dp.reference_values(state,self.steps[10])[key],self.steps[10]['parameters']['offsets_mm'][i-1])
            state['embedded_trials'][key] = i
        self.assertIsNone(dp.missing_trial(state,self.steps[10]))

    def test_trial_report_preserves_review_and_escapes_user_text(self):
        from ai_cad.engineering_report import render_html
        from ai_cad.steering_wheel.checks import engineering_report
        self.definition['design_policy']['engineering_trial'] = True
        step = self.steps[16]
        out = dict(file='proof.CATPart',sha256='a'*64,measurements={},
                   design_decision=dict(engineering_trial=dp.trial_notice(self.definition,step)))
        state=dict(flow=self.definition,run_id='trial',revision=7,outputs={step['output']:out},
                   instructions=[dict(text='<script>alert(1)</script>',feedback=[],reason='读回后调整',
                                      changes={'baffle_thickness_mm':8.4},revision=4)])
        text=render_html(engineering_report(state),'report.json')
        for label in ['重点复核','100–102','proof.CATPart','&lt;script&gt;','读回后调整']:
            self.assertIn(label,text)
        self.assertNotIn('<script>',text)

    def test_source_stop_precedes_cad_and_is_reported(self):
        for i in (10,16,17,18,19,20):
            step = dict(self.steps[i],inputs={},engineering_rules=[])
            step.pop('checks',None)
            definition = dict(self.definition,steps=[step],external_objects={},input_roles={},engineering_checks=['Q02'])
            with self.subTest(step=step['id']),tempfile.TemporaryDirectory() as tmp,patch.object(
                    runtime.cad_execution,'execute') as cad:
                _,s = runtime.start(definition,{},tmp)
                self.assertEqual(s['status'],'needs_input',s.get('error'))
                self.assertEqual(s['engineering_report']['design_scope']['source_issues'],s['input_issues'])
                self.assertEqual(s['input_issues'][0]['category'],'design_source')
                cad.assert_not_called()
                self.assertFalse(s.get('executions'))
            self.assertIsNotNone(dp.source_issue(dict(definition,design_policy={}),step))

    def test_unsupported_numeric_defaults_wait_without_geometry(self):
        values=runtime.validated_values(self.definition,{})
        state=dict(flow=self.definition,parameters=values,outputs={},
                   parameter_sources=dp.initial_sources(self.definition,{},values))
        for i,key in [(2,'reference_offset_mm'),(4,'guide_extension_mm'),(5,'section9_offset_mm')]:
            self.assertEqual(dp.missing_trial(state,self.steps[i])['parameter'],key)
        state['parameter_sources']['reference_offset_mm']='explicit_trial'
        self.assertIsNone(dp.missing_trial(state,self.steps[2]))

    def test_explicit_profile_scope_and_width_lock(self):
        from ai_cad.proposal_service import _trial_basis
        from ai_cad.steering_wheel.section_pair_profiles import verify_f14, _specification
        request={'requirement':'采用V1.1第14页12点截面规格'}
        record=dict(purpose='initial',review_history=[],request=request,
                    proposal=dict(decision='propose',parameters={}))
        basis=_trial_basis(record,self.definition)
        request['requirement']='不要采用V1.1第14页12点截面规格'
        self.assertNotIn('section12_spec',_trial_basis(record,self.definition))
        self.assertIsNone(dp.source_issue(self.definition,self.steps[9]))
        task=copy.deepcopy(self.definition)
        dp.configure_design(self.definition,task,basis)
        self.assertIsNone(dp.source_issue(task,self.steps[9]))
        self.assertIsNone(dp.source_issue(task,self.steps[6]))
        sources=dp.initial_sources(task,{},runtime.validated_values(task,{}))
        self.assertEqual(sources['section12_width_mm'],'spec_f14')
        self.assertEqual(sources['section9_width_mm'],'tree_rim_template')
        with self.assertRaises(ValueError):
            runtime.validated_values(task,{'section12_width_mm':14})
        spec=_specification('12')
        verify_f14(spec)
        next(c for c in spec['constraints'] if c['name']=='偏移.115')['mode']=1
        with self.assertRaises(ValueError):
            verify_f14(spec)

    def test_rotated_ellipse_requires_one_closed_conic(self):
        from ai_cad.steering_wheel import section_ellipse as el, section_placement as sp
        def point(t):
            return [-160+8*math.cos(t)-3*math.sin(t),98+6*math.cos(t)+4*math.sin(t)]
        extreme=point(math.atan2(3,-8))
        points=[point(math.tau*i/32) for i in range(33)]
        for ps in (points,points[::-1]):
            record=el.recognize(ps,extreme)
            self.assertLess(math.dist(record['center_uv_mm'],[-160,98]),1e-7)
            observation=dict(ellipse12=record,extremes_uv_mm={'12':extreme,'9':[-175,98],'6':[168,98]})
            solution=sp.derive(observation,dict(center9_v_mm=98,center6_v_mm=98,seam_drop_mm=0))
            self.assertEqual(solution['targets_uv_mm']['12'],[-160.,98.])
        self.assertIsNone(el.recognize(points[:-1],extreme))
        self.assertIsNone(el.recognize(points+points[1:],extreme))
        self.assertIsNone(el.recognize(points,[-170,98]))
        points[4][1]+=.001
        self.assertIsNone(el.recognize(points,extreme))

    def test_locator_height_follows_neutral_and_rejects_stale_dimension(self):
        from unittest.mock import Mock
        from ai_cad.steering_wheel import reference_spoke as rs
        part, sketch = Mock(), Mock()
        part.Parameters.Item.side_effect = {
            'AiCad_BaffleBottomReserve': Mock(Value=3.0),
            'AiCad_BaffleThickness': Mock(Value=9.0)}.__getitem__
        c = sketch.Constraints.Item.return_value
        c.Status = c.Mode = 0
        c.Dimension.OptionalRelation.Name = 'AiCad_SpokeNeutralHeight'
        with patch.object(rs, '_neutral_offset', return_value=Mock(Value=7.5)):
            c.Dimension.Value = 7.5
            self.assertEqual(rs.locator_height(part, sketch), 7.5)
            c.Dimension.Value = 7.2
            with self.assertRaises(ValueError):
                rs.locator_height(part, sketch)

    def test_cover_uses_only_local_foam_and_never_certifies_ds(self):
        from ai_cad.proposal_service import _trial_basis
        from ai_cad.steering_wheel.material_sections import audit, cover_offset_magnitude
        request={'requirement':'底罩发泡厚度为3.6毫米'}
        record=dict(purpose='initial',review_history=[],request=request,
                    proposal=dict(decision='propose',parameters={}))
        task=copy.deepcopy(self.definition)
        dp.configure_design(self.definition,task,_trial_basis(record,self.definition))
        groups=[dict(id='Q07'),dict(id='Q08')]
        cover,bridge=audit(groups,cover_foam_mm=task['design_policy']['cover_foam_mm'])
        self.assertEqual(cover['offset_magnitude']['magnitude_mm'],3.6)
        self.assertFalse(cover['offset_magnitude']['applied'])
        self.assertTrue(cover['skipped_decision'])
        self.assertEqual(bridge,audit(groups)[1])
        self.assertIn('missing_input',audit(groups)[0])
        self.assertEqual(audit(groups,sample=True)[0]['offset_magnitude']['magnitude_mm'],3.)
        for value in (True,-1,0,math.inf,math.nan,'3'):
            with self.assertRaises(ValueError):
                cover_offset_magnitude(value)
        request['requirement']+='，底罩发泡厚度为4mm'
        with self.assertRaises(flow.ParameterPolicyError):
            _trial_basis(record,self.definition)

    def test_default_rim_template_keeps_placement_and_offset_independent(self):
        from ai_cad.steering_wheel import section_placement as pl, section_pair_profiles as pair
        from ai_cad.steering_wheel.section_profile import specification9
        values=runtime.validated_values(self.definition,{})
        observation=dict(extremes_uv_mm={'12':[-180,96],'6':[184,100],'9':[-190,100]},
                         frame9=[0,0,0,0,1,0,0,0,1])
        record=dict(sha256='a'*64,measurements=dict(placement=observation,axis_data=observation['frame9']))
        state=dict(flow=self.definition,parameters=values,outputs={self.steps[5]['output']:record},
                   parameter_sources=dp.initial_sources(self.definition,{},values))
        for i,clock in [(6,'9'),(9,'12'),(11,'6')]:
            self.assertIsNone(dp.source_issue(self.definition,self.steps[i]))
            self.assertEqual(state['parameter_sources'][f'section{clock}_width_mm'],'tree_rim_template')
            spec=specification9() if clock=='9' else pair._specification(clock)
            pair.verify_template(clock,spec)
            next(c for c in spec['constraints'] if c.get('dimension')==110.)['dimension']=95.
            with self.assertRaises(ValueError):
                pair.verify_template(clock,spec)
        self.assertEqual(dp.source_issue(self.definition,self.steps[10])['rows'],'93–97')
        step=self.steps[6]
        self.assertEqual(dp.missing_trial(state,step)['parameter'],'center12_u_mm')
        state['embedded_trials']=dict(zip(pl.TRIALS,[-177,100,100,100,0]))
        self.assertIsNone(dp.missing_trial(state,step))
        prepared,decision=dp.prepare(step,flow.resolve(step['parameters'],values),state,{'source':record})
        self.assertEqual(prepared['center_uv_mm'],[-185,100])
        self.assertEqual(decision['rim_template']['width_mm'],13.)
        self.assertEqual(decision['bindings']['section9_width_mm']['origin'],'tree_rim_template')
        values['section9_width_mm']=14.
        self.assertEqual(dp.initial_sources(self.definition,{},values)['section9_width_mm'],'default')

    def test_new_design_uses_bound_geometry_for_plane_and_both_extensions(self):
        values=runtime.validated_values(self.definition,{})
        state=dict(flow=self.definition,parameters=values,outputs={},
                   parameter_sources=dp.initial_sources(self.definition,{},values))
        for i,data in [(2,dict(point_mm=[0,0,0],normal=[0,1,0])),
                       (4,dict(origin_mm=[0,0,0],x=[1,0,0],y=[0,1,0]))]:
            step=self.steps[i]
            source=dict(sha256='b'*64,measurements=data)
            state['outputs'][step['inputs']['source']]=source
            self.assertIsNone(dp.missing_trial(state,step))
            args,record=dp.prepare(step,flow.resolve(step['parameters'],values),state,{'source':source})
            if i==2:
                self.assertGreater(args['offset_mm'],record['derived']['operands_mm']['max_projection'])
                self.assertEqual(record['bindings']['reference_offset_mm']['origin'],'geometry')
            else:
                self.assertIsNone(args['crossing_plan']['margin_mm'])
                for key in ('six','twelve'):
                    self.assertIsNone(args['guides'][key]['extension']['length_mm'])
                self.assertNotIn('guide_extension_mm',record['bindings'])

    def test_projected_envelope_bounds_arcs_and_reversed_lines(self):
        from ai_cad.steering_wheel.spoke_extent import projected_bounds
        p=[1.,2.,3.]
        line=([1,2,4],[1,2,8],4)
        arc=([0,2,3],[2,2,3],math.pi)
        lo,hi=projected_bounds([line,arc],p,[0,0,2])
        self.assertEqual(hi,5.)
        self.assertLess(lo,-1.)
        self.assertEqual(projected_bounds([line,arc],p,[0,0,-2]),(-hi,-lo))
        for bad in ([],[(p,[1,2,8],2)],[(p,p,math.nan)]):
            with self.assertRaises(ValueError):
                projected_bounds(bad,p,[0,0,1])

    def test_technical_lengths_not_read_from_sample(self):
        from ai_cad.steering_wheel.spoke_extent import trial_depth
        from ai_cad.steering_wheel.reference_spoke_bridges import verify_join, JOIN_MM
        from unittest.mock import Mock
        inputs=self.steps[19]['parameters']
        for name in ('rim','middle','baffle'):
            spec=inputs[name]
            self.assertNotIn('pad_half_length_mm',spec)
            self.assertFalse(set(spec['draft']) & {'begin_mm','end_mm','extrude_begin_mm','extrude_end_mm'})
            self.assertFalse(set(spec.get('boundary',spec.get('boundary_sources'))) & {'pocket_depth_mm','depth_mm'})
        a=trial_depth(64,25,inputs['middle'])
        self.assertAlmostEqual(trial_depth(65,27,inputs['middle'])-a,3.)
        with self.assertRaises(ValueError):
            trial_depth(8,25,inputs['middle'])
        join=Mock()
        join.GetDeviation.return_value=JOIN_MM
        join.GetConnex.return_value=True
        self.assertEqual(verify_join(join),JOIN_MM)
        join.GetConnex.return_value=False
        with self.assertRaises(ValueError):
            verify_join(join)
        join.GetConnex.return_value=True
        join.GetDeviation.return_value=JOIN_MM*2
        with self.assertRaises(ValueError):
            verify_join(join)
