"""关联原点契约：显式方向及多交点处理，不把替身测试计为CAD验收。"""
import copy
import unittest
from unittest.mock import MagicMock, patch

from ai_cad.steering_wheel import native_datum


class NativeDatumTests(unittest.TestCase):
    def setUp(self):
        self.parameters = {role + '_path': [{'collection': 'HybridShapes', 'name': role}]
                           for role in ('symmetry', 'column', 'seed', 'bottom')}
        self.parameters.update(line_limits_mm=[-50, 50], allow_non_coplanar=False,
                               positive_y=[0, 1, 0], positive_z=[0, 0, 1])

    def test_frozen_extension_is_not_replaced_by_auto_search(self):
        from ai_cad.steering_wheel import design_parameters as dp
        step=dict(operation='rim_guides',inputs={'source':'basis'})
        spec={}
        state=dict(flow=dict(parameters={'guide_extension_mm':spec},design_policy={'new_input':True}),
                   outputs={'basis':{'measurements':dict(origin_mm=[0,0,0],y=[0,1,0])}},
                   parameter_sources={'guide_extension_mm':'default'})
        self.assertTrue(dp._use_margin(state,step))
        spec['freeze']=dict(at='start',source='fixture')
        self.assertFalse(dp._use_margin(state,step))

    def test_search_offset_follows_selected_edges_and_preserves_explicit_override(self):
        from ai_cad.steering_wheel import design_parameters as dp
        from ai_cad.engineering_report import design_lines
        step = dict(id='search', operation='native_reference_distance', inputs={'source':'sym'},
                    parameters={'offset_mm':{'parameter':'reference_offset_mm'}})
        edge = dict(samples_mm=[0,-30,0, 0,-35,0, 0,-40,0], length_mm=12)
        guide = dict(operation='rim_guides', parameters={'guides':{'nine':{'edges':[edge]}}})
        source = dict(sha256='a'*64, measurements=dict(point_mm=[0,10,0],normal=[0,1,0]))
        key = 'reference_offset_mm'
        state = dict(flow=dict(steps=[step,guide],design_policy={'new_input':True},
                               parameters={key:{'unit':'mm'}}), outputs={'sym':source},
                     parameter_sources={key:'default'}, parameters={key:300})
        self.assertIsNone(dp.missing_trial(state,step))
        def prepare():
            return dp.prepare(step,dict(offset_mm=state['parameters'][key]),state,{'source':source})
        params,record = prepare()
        self.assertEqual(params['offset_mm'],62)
        self.assertEqual(params['search_outward'],[0,-1,0])
        spec=state['flow']['parameters'][key]
        spec.update(default=300,freeze={'at':'default','source':'fixture'})
        self.assertIsNone(dp.missing_trial(state,step))
        self.assertEqual(prepare()[0]['offset_mm'],300)
        spec.pop('freeze')
        spec['min']=63
        with self.assertRaises(ValueError):
            prepare()
        spec.pop('min')
        self.assertEqual(record['bindings'][key]['value'],62)
        self.assertEqual(record['derived']['symmetry_sha256'],source['sha256'])
        self.assertIn('本件几何推导',''.join(design_lines([record])))
        self.assertNotIn('300',''.join(design_lines([record])))
        source['measurements']['normal']=[0,-1,0]
        self.assertEqual(prepare()[0],params)
        source['measurements']['point_mm'][1]=15
        self.assertEqual(prepare()[0]['offset_mm'],67)
        edge['length_mm']=20
        self.assertEqual(prepare()[0]['offset_mm'],75)
        for origin in ('explicit_trial','revision'):
            state['parameter_sources'][key]=origin
            state['parameters'][key]=310
            params,record=prepare()
            self.assertEqual(params['offset_mm'],310)
            self.assertEqual(params['search_outward'],[0,-1,0])
            self.assertNotIn('derived',record)
        state['parameters'][key]=40
        with self.assertRaisesRegex(ValueError,'未越过'):
            prepare()
        state['flow']['design_policy']['new_input']=False
        state['parameter_sources'][key]='default'
        state['parameters'][key]=300
        self.assertEqual(prepare()[0]['offset_mm'],300)

    def test_explicit_distance_does_not_replace_missing_selection(self):
        from ai_cad.steering_wheel import design_parameters as dp
        key='reference_offset_mm'
        step=dict(id='reference_distance',operation='native_reference_distance',
                  parameters={'offset_mm':{'parameter':key}},inputs={'source':'sym'})
        state=dict(flow=dict(steps=[step],design_policy={'new_input':True},parameters={key:{'unit':'mm'}}),
                   parameters={key:310},parameter_sources={key:'explicit_trial'})
        with self.assertRaisesRegex(ValueError,'9 点选边'):
            dp.prepare(step,dict(offset_mm=310),state,{})

    def test_oriented_search_is_independent_of_native_direction(self):
        y=[0,1,0]
        self.assertEqual(native_datum.extremum_for(y,y),1)
        self.assertEqual(native_datum.extremum_for([0,-1,0],y),0)
        with self.assertRaises(ValueError):
            native_datum.extremum_for([1,0,0],y)
        for sign in (-1,1):
            outward=[0,sign,0]
            origin=[5,10,0]
            point=[0,10+sign*40,8]
            target=[0,10+sign*50,8]
            self.assertEqual(native_datum.verify_search_side(origin,outward,50,point,target,10),40)
            with self.assertRaises(ValueError):
                native_datum.verify_search_side(origin,[0,-sign,0],50,point,target,10)
            with self.assertRaises(ValueError):
                native_datum.verify_search_side(origin,outward,50,point,target,9)

    def test_oriented_search_rejects_ambiguous_flags_and_readback_drift(self):
        params=dict(search_outward=[0,1,0],plane_path=[],surface_path=[],offset_mm=30)
        native_datum.validate_reference_distance(params)
        with self.assertRaises(ValueError):
            native_datum.validate_reference_distance(dict(params,extremum_type=1,reverse_offset=True))
        before=dict(search_direction=dict(extremum_type=0,reverse_offset=False))
        after=dict(search_direction=dict(extremum_type=1,reverse_offset=False))
        with self.assertRaisesRegex(ValueError,'方向重开'):
            native_datum.verify_reopened('native_reference_distance',before,after,params)

    def test_search_rejects_inconsistent_edges_before_cad(self):
        from ai_cad.steering_wheel.design_parameters import search_offset
        from ai_cad.steering_wheel.inputs import InputSelectionError
        symmetry=dict(point_mm=[0,0,0],normal=[0,1,0])
        for length,y in [(50,2),(1,-5),(float('nan'),-5),(True,-5)]:
            with self.assertRaises(InputSelectionError):
                search_offset(symmetry,[dict(samples_mm=[0,y,0,0,-10,0,0,-15,0],length_mm=length)])

    def test_nine_side_determines_search_and_projected_span_not_gap(self):
        from ai_cad.steering_wheel.design_parameters import origin_span
        from ai_cad.steering_wheel.inputs import InputSelectionError
        symmetry=dict(point_mm=[3,10,8],normal=[0,1,0])
        distance=dict(surface_point_mm=[10,-50,4],plane_point_mm=[10,-90,4],
                      minimum_distance_mm=40,offset_mm=100)
        edges=[dict(samples_mm=[3,-20,1,2,-30,4,2,-50,1])]
        for sign in (1,-1):
            symmetry['normal']=[0,sign,0]
            for offset in (100,140):
                d=dict(distance,offset_mm=offset,plane_point_mm=[10,10-offset,4],minimum_distance_mm=offset-60)
                self.assertEqual(origin_span(symmetry,d,edges)['value_mm'],[-60,60])
        moved=dict(distance,surface_point_mm=[10,-55,4],minimum_distance_mm=35)
        self.assertEqual(origin_span(symmetry,moved,edges)['value_mm'],[-65,65])
        for invalid in ([],[dict(samples_mm=[3,40,1,2,30,4,2,20,1])],
                        [dict(samples_mm=[3,-20,1,2,30,4,2,-50,1])]):
            with self.assertRaises(InputSelectionError):
                origin_span(symmetry,distance,invalid)
        with self.assertRaises(InputSelectionError):
            origin_span(symmetry,dict(distance,minimum_distance_mm=45),edges)

    def test_design_axes_follow_rigid_motion_and_column_reversal(self):
        origin=[4,5,6]
        seed=[5,-15,14]
        y=[0,1,0]
        for sign in (-1,1):
            self.assertEqual(native_datum.local_senses(origin,seed,y,[0,0,sign]),[0,0,1])
            rotate=lambda p:[p[2],p[0],p[1]]
            move=lambda p:[x+offset for x,offset in zip(rotate(p),[30,5,-9])]
            self.assertEqual(native_datum.local_senses(move(origin),move(seed),rotate(y),
                                                       rotate([0,0,sign])),[1,0,0])
        for bad in ([5,6,14],[5,-15,6],[5,5,14]):
            with self.assertRaises(ValueError):
                native_datum.local_senses(origin,bad,y,[0,0,1])

    def test_new_axis_consumes_reopened_nine_and_ignores_template_hints(self):
        from ai_cad.steering_wheel import design_parameters as dp
        from ai_cad.steering_wheel.inputs import InputSelectionError
        spec=dict(self.parameters,positive_y=[0,-1,0],positive_z=[0,0,-1])
        step=dict(id='origin',operation='native_datum',parameters=spec)
        guides={name:dict(edges=[dict(samples_mm=[i,-20,1,i,-30,4,i,-50,1])])
                for i,name in enumerate(('twelve','nine','six'))}
        steps=[dict(operation='native_symmetry',output='sym'),step,
               dict(operation='rim_guides',parameters=dict(guides=guides))]
        sym=dict(point_mm=[3,10,8],normal=[0,-1,0])
        state=dict(flow=dict(steps=steps,design_policy=dict(new_input=True)),
                   outputs={'sym':dict(sha256='a'*64,measurements=sym)})
        evidence=dict(surface_point_mm=[10,-50,4],plane_point_mm=[10,-90,4],
                      minimum_distance_mm=40,offset_mm=100,reopened_verified=True,
                      search_direction=dict(outward=[0,-1,0]))
        inputs=dict(source=dict(sha256='b'*64,measurements=evidence))
        params,decision=dp.prepare(step,spec,state,inputs)
        self.assertEqual(params['positive_y'],[0,1,0])
        self.assertNotIn('positive_z',params)
        self.assertEqual(params['nine_seed_mm'],evidence['surface_point_mm'])
        self.assertEqual(native_datum.validate(params),([0,1,0],None))
        for change in (dict(reopened_verified=False),dict(search_direction=dict(outward=[0,1,0]))):
            inputs['source']['measurements']=dict(evidence,**change)
            with self.assertRaises(InputSelectionError):
                dp.prepare(step,spec,state,inputs)

    def test_datum_saved_readback_must_preserve_origin_and_search(self):
        before=dict(origin_mm=[0,0,0],x=[1,0,0],y=[0,1,0],z=[0,0,1],up_to_date=1,line_limits_mm=[-50,50])
        native_datum.verify_reopened('native_datum',before,before,self.parameters)
        for changed in (dict(line_limits_mm=[-49,50]),dict(origin_mm=[0,1,0]),dict(up_to_date=0)):
            with self.assertRaises(ValueError):
                native_datum.verify_reopened('native_datum',before,dict(before,**changed),self.parameters)
        distance=dict(surface_point_mm=[0,10,0],plane_point_mm=[0,50,0],offset_mm=50,
                      minimum_distance_mm=40,line_length_mm=40,up_to_date=1)
        with self.assertRaises(ValueError):
            native_datum.verify_reopened('native_reference_distance',distance,
                                         dict(distance,line_length_mm=39),{'offset_mm':50})

    def test_missing_or_extra_construction_policy_is_rejected(self):
        missing = copy.deepcopy(self.parameters)
        del missing['allow_non_coplanar']
        for parameters in (missing, {**self.parameters, 'extrapolate': True}):
            with self.assertRaises(ValueError):
                native_datum.validate(parameters)
        for value in (0, 1, 'false', None):
            with self.assertRaisesRegex(ValueError, 'explicit boolean'):
                native_datum.validate({**self.parameters, 'allow_non_coplanar': value})

    def test_line_limits_and_axis_orientation_are_validated(self):
        for limits in ([0, 0], [5, 2], [False, 10], [0, float('nan')]):
            with self.assertRaisesRegex(ValueError, 'Line limits'):
                native_datum.validate({**self.parameters, 'line_limits_mm': limits})
        with self.assertRaisesRegex(ValueError, 'orthogonal'):
            native_datum.validate({**self.parameters, 'positive_z': [0, 1, 1]})
        y, z = native_datum.validate({**self.parameters, 'positive_y': [0, -4, 0]})
        self.assertEqual(y, [0, -1, 0])
        self.assertEqual(z, [0, 0, 1])

    def test_multiple_distinct_intersections_are_not_silently_reduced(self):
        doc = MagicMock()
        doc.Selection.Count2 = 2
        with patch.object(native_datum, '_values', side_effect=[[0, 0, 0], [0, 0, 3]]):
            with self.assertRaisesRegex(ValueError, 'one unique point; found 2'):
                native_datum._unique_point(doc, object())
        self.assertEqual(doc.Selection.Clear.call_count, 2)

    def test_duplicate_topological_vertices_are_one_geometric_point(self):
        doc = MagicMock()
        doc.Selection.Count2 = 2
        with patch.object(native_datum, '_values', side_effect=[[1, 2, 3], [1, 2, 3]]):
            self.assertEqual(native_datum._unique_point(doc, object()), [1, 2, 3])
        doc.Selection.Count2 = 0
        with self.assertRaisesRegex(ValueError, 'found 0'):
            native_datum._unique_point(doc, object())

    def test_reference_distance_requires_explicit_side_and_positive_offset(self):
        parameters = {'plane_path': [], 'surface_path': [], 'offset_mm': 30,
                      'reverse_offset': False, 'extremum_type': 0}
        native_datum.validate_reference_distance(parameters)
        for changes in ({'offset_mm': -1}, {'offset_mm': float('inf')}, {'extremum_type': True},
                        {'extremum_type': 2}, {'reverse_offset': 1}, {'precision_mm': 0.01}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                native_datum.validate_reference_distance({**parameters, **changes})

    def test_multiple_extrema_select_only_unique_global_minimum(self):
        first, second = object(), object()
        plane = MagicMock()
        plane.GetMinimumDistance.side_effect = [112.3411, 112.3414]
        with patch.object(native_datum, '_point_candidates', return_value=[([0,0,0], first), ([0,1,0], second)]):
            self.assertIs(native_datum._minimum_candidate(None, None, plane, 112.3411), first)

    def test_tied_minima_and_wrong_extremum_side_are_rejected(self):
        for distances in ([112.3411, 112.3411], [487.658, 487.659]):
            plane = MagicMock()
            plane.GetMinimumDistance.side_effect = distances
            with patch.object(native_datum, '_point_candidates', return_value=[([0,0,0], object()), ([0,1,0], object())]):
                with self.assertRaisesRegex(ValueError, 'unique global minimum'):
                    native_datum._minimum_candidate(None, None, plane, 112.3411)


if __name__ == '__main__':
    unittest.main()
