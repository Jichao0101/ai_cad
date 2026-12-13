import copy
import json
import unittest
import hashlib
import tempfile
from unittest.mock import Mock, patch
from pathlib import Path
from ai_cad.guide_chain import match_edge
from ai_cad.steering_wheel import rim_guides,flow


class RimGuideTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]
        self.definition=json.loads((root/'src/ai_cad/steering_wheel/workflows/reference_rim_guides_flow.json').read_text(encoding='utf-8'))
        self.parameters=flow.resolve(next(s for s in self.definition['steps'] if s['id']=='rim_guides')['parameters'],{'guide_extension_mm':5})

    def test_independent_curve_travel_to_plane_and_explicit_margin(self):
        solve=rim_guides.crossing_extension
        a=solve(-2.,3.,lambda length:length*.5-2)
        b=solve(-2.,3.,lambda length:length-2)
        self.assertAlmostEqual(a['length_mm'],7.)
        self.assertAlmostEqual(b['length_mm'],5.)
        self.assertAlmostEqual(a['end_mm'],1.5)
        self.assertEqual(solve(-.000036,3.,lambda length:length-.000036)['length_mm'],3.)
        self.assertEqual(solve(4.,3.,lambda length:self.fail())['length_mm'],0.)
        for start,measure in [(1.,lambda t:t),(-1.,lambda t:-1.),(-1.,lambda t:-1.-t),
                              (-1.,lambda t:float('nan')),(-2.,lambda t:min(t-2,3-t)),
                              (-2.,lambda t:-2+.0001*t)]:
            with self.assertRaises(ValueError):
                solve(start,3.,measure)

    def test_auto_crossing_uses_measured_projection_and_limits_search(self):
        solve=rim_guides.crossing_extension
        self.assertEqual(solve(.0015,None,lambda _:self.fail())['length_mm'],0)
        solution=solve(-2,None,lambda x:x/4-2)
        self.assertAlmostEqual(solution['to_plane_mm'],8)
        self.assertGreater(solution['end_mm'],.001)
        self.assertGreater(len(solution['attempts']),1)
        with self.assertRaises(ValueError):
            solve(0,None,lambda x:x*1e-6)

    def test_new_guide_automatic_margin_and_total_length_override_distinct(self):
        from ai_cad.steering_wheel import design_parameters as dp
        from ai_cad.engineering_report import design_lines
        step=next(s for s in self.definition['steps'] if s['operation']=='rim_guides')
        self.definition['design_policy']={'new_input':True}
        basis=dict(sha256='a'*64,measurements=dict(y=[0,1,0],x=[1,0,0],origin_mm=[0,0,0]))
        key='guide_extension_mm'
        state=dict(flow=self.definition,outputs={step['inputs']['source']:basis},
                   parameters={key:5},parameter_sources={key:'default'})
        self.assertIsNone(dp.missing_trial(state,step))
        params,decision=dp.prepare(step,copy.deepcopy(self.parameters),state,{'source':basis})
        self.assertIsNone(params['crossing_plan']['margin_mm'])
        self.assertNotIn(key,decision['bindings'])
        self.assertNotIn('guide_margin_mm',decision['bindings'])
        self.assertTrue(params['trim_on_source'])
        self.assertEqual([v['origin'] for v in decision['bindings'].values()],['guide_seed']*4)
        self.assertIn('分缝待核',''.join(design_lines([decision])))
        state['embedded_trials']={'guide_margin_mm':3.,'six_cut_1':.53}
        self.assertIsNone(dp.missing_trial(state,step))
        params,decision=dp.prepare(step,copy.deepcopy(self.parameters),state,{'source':basis})
        self.assertEqual(params['guides']['six']['cuts'][0]['ratio'],.53)
        self.assertEqual(decision['bindings']['six_cut_1']['origin'],'explicit_trial')
        self.assertEqual(params.pop('station_plan')['normal'],[1.,0.,0.])
        plan=params.pop('crossing_plan')
        self.assertEqual(plan['margin_mm'],3.)
        self.assertNotIn(key,decision['bindings'])
        rim_guides.validate(params,solve_crossing=True)
        with self.assertRaises(ValueError):
            rim_guides.validate(params)
        self.assertIn('余量',''.join(design_lines([decision])))
        state['parameter_sources'][key]='revision'
        params,decision=dp.prepare(step,copy.deepcopy(self.parameters),state,{'source':basis})
        self.assertNotIn('crossing_plan',params)
        self.assertEqual(decision['bindings'][key]['value'],5)

    def test_station_half_axis_identifies_opposite_roots_on_same_section(self):
        plan = dict(origin_mm=[11,7,9], normal=[0,0,-1], toward_nine=[0,-1,0])
        for name,point in [('twelve',[11,7,19]),('six',[11,7,-1]),('nine',[11,-3,9])]:
            opposite = [2*x-y for x,y in zip(plan['origin_mm'],point)]
            self.assertEqual(rim_guides._station_projection(opposite,plan,name),0)
            self.assertEqual(rim_guides._station_radius(point,plan,name),10)
            for wrong in (opposite, plan['origin_mm']):
                with self.assertRaisesRegex(rim_guides.InputSelectionError,'局部轴向'):
                    rim_guides._station_radius(wrong,plan,name)

    def test_station_uses_measured_arc_and_overrides_only_one_side(self):
        root = rim_guides.solve_station(120., lambda r: 60*(r-.46)+10*(r-.46)**3,'nine')
        self.assertAlmostEqual(root,.46,places=6)
        low, high = rim_guides.station_cuts(root,{},.3)
        self.assertAlmostEqual(low,.16,places=6)
        self.assertAlmostEqual(high,.76,places=6)
        self.assertEqual(rim_guides.station_cuts(root,{'nine_cut_2':.7},.3),(low,.7))
        self.assertEqual(rim_guides.station_cuts(root,{'nine_cut_1':.22},.3),(.22,high))
        self.assertEqual(rim_guides.solve_station(120.,lambda r:100*(r-.5),'nine'),.5)

    def test_station_rejects_reversed_ambiguous_missing_and_infeasible(self):
        for fn in (lambda r: 50-r*100, lambda r:r+1, lambda r:float("nan"),
                   lambda r:(r-.2)*(r-.5)*(r-.8),lambda r:150*(r-.5)):
            with self.assertRaises(ValueError):
                rim_guides.solve_station(100.,fn,'nine')
        for ratio, trial in ((.2,{}),(.9,{}),(.45,{'nine_cut_1':.48}),(.5,{'nine_cut_2':.5})):
            with self.assertRaises(ValueError):
                rim_guides.station_cuts(ratio,trial,.3)

    def test_station_decision_uses_actual_cuts_in_report(self):
        from ai_cad.steering_wheel import design_parameters as dp
        from ai_cad.engineering_report import design_lines
        step=next(s for s in self.definition['steps'] if s['operation']=='rim_guides')
        self.definition['design_policy']={'new_input':True}
        basis=dict(sha256='a'*64,measurements=dict(y=[0,1,0],x=[1,0,0],origin_mm=[0,0,0]))
        state=dict(flow=self.definition,outputs={step['inputs']['source']:basis},
                   parameters={'guide_extension_mm':5},parameter_sources={'guide_extension_mm':'default'},
                   embedded_trials={'nine_cut_1':.21})
        params,decision=dp.prepare(step,copy.deepcopy(self.parameters),state,{'source':basis})
        self.assertEqual(params['station_plan'],dict(origin_mm=[0,0,0],normal=[1,0,0],
                         continuous_mm=None,toward_nine=[0,-1,0],overrides={'nine_cut_1':.21}))
        dp.register_stations(decision,dict(nine=dict(continuous_mm=None,station_ratio=.47,source_length_mm=100,
                            cut_ratios=[.21,.77],residual_mm=0,overrides={'nine_cut_1':.21})))
        self.assertEqual(decision['bindings']['nine_cut_1']['origin'],'explicit_trial')
        self.assertEqual(decision['bindings']['nine_cut_2']['origin'],'geometry')
        self.assertEqual(decision['bindings']['nine_cut_2']['value'],.77)
        self.assertEqual(decision['trim_plan']['nine']['retained_interval'],[.21,.77])
        self.assertIn('26 / 30 mm',''.join(design_lines([decision])))
        del basis['measurements']['x']
        with self.assertRaisesRegex(ValueError, '设计 X'):
            dp.prepare(step,copy.deepcopy(self.parameters),state,{'source':basis})

    def test_end_station_converts_extended_arc_to_original_cut(self):
        from ai_cad.steering_wheel.design_parameters import register_stations
        plan = dict(continuous_mm=None, overrides={})
        for offset in (-2., 3., 0.):
            for extension in (5., 9.):
                length = 100. + extension
                station = rim_guides.solve_station(length, lambda r: r*length-extension-offset, 'six')
                mm = station*length-extension
                self.assertAlmostEqual(mm, offset)
                for name in ('twelve', 'six'):
                    ratio, = rim_guides.cut_ratios(name, mm, 100., plan)
                    self.assertAlmostEqual(ratio*100 - mm, 60.)
        plan['overrides']['six_cut_1'] = .55
        self.assertEqual(rim_guides.cut_ratios('six',3.,100.,plan), (.55,))
        decision = dict(trim_plan={'six':dict(start_index=1)}, bindings={'six_cut_1':dict(origin='explicit_trial')})
        register_stations(decision, {'six':dict(cut_ratios=[.55], overrides=plan['overrides'])})
        self.assertAlmostEqual(decision['trim_plan']['six']['retained_interval'][0],.45)
        self.assertEqual(decision['bindings']['six_cut_1']['origin'],'explicit_trial')

    def test_continuous_guide_uses_full_arc_and_rejects_partial_or_cross_group_cuts(self):
        def edge(a,b):
            return dict(edges=[dict(length_mm=abs(a-b), samples_mm=[0,0,a,0,0,(a+b)/2,0,0,b])])
        guides = dict(twelve=edge(100,80),nine=edge(20,80),six=edge(20,0))
        full = rim_guides.trim_topology(guides)
        self.assertEqual(full,100.)
        plan = dict(continuous_mm=full, overrides={})
        self.assertEqual(rim_guides.cut_ratios('twelve',0,20,plan), (.75,))
        self.assertEqual(rim_guides.cut_ratios('six',1,20,plan), (.8,))
        lo,hi = rim_guides.cut_ratios('nine',27,60,plan)
        self.assertAlmostEqual(lo*60,7)
        self.assertAlmostEqual(hi*60,47)
        for role,position,length in [('nine',18,60),('six',0,12)]:
            with self.assertRaises(ValueError):
                rim_guides.cut_ratios(role,position,length,plan)
        guides['six']=edge(19,0)
        with self.assertRaisesRegex(ValueError,'一处'):
            rim_guides.trim_topology(guides)
        guides['twelve']=edge(100,81)
        self.assertIsNone(rim_guides.trim_topology(guides))

    def test_already_crossed_does_not_require_extension_feature(self):
        from ai_cad.steering_wheel.design_parameters import crossing_measurements
        parameters=self.parameters
        for name in ('six','twelve'):
            parameters['guides'][name]['extension']=None
        basis=dict(origin_mm=[0,0,0],y=[0,1,0])
        guides=dict(nine=dict(samples_mm=[0,-1,0]*3),
                    twelve=dict(samples_mm=[0,2,0,0,-1,0,0,-4,0]),
                    six=dict(samples_mm=[0,-3,0,0,-1,0,0,1,0]))
        measured=crossing_measurements(basis,guides,parameters)
        self.assertEqual(measured['six_crossing_mm'],1.)
        self.assertEqual(measured['twelve_crossing_mm'],2.)

    def test_source_trim_leaves_split_at_same_arc_when_extension_changes(self):
        for length in (100.004, 105., 120.):
            for end,lo,hi in [(0,0,.6),(1,.4,1)]:
                retained=rim_guides.source_trim_length(100.,length,{'boundary_end':end},lo,hi)
                self.assertAlmostEqual(length-retained,40)
        with self.assertRaises(ValueError):
            rim_guides.source_trim_length(100.,105.,{'boundary_end':1},0,.6)

    def test_margin_and_explicit_total_have_distinct_retry_identity(self):
        key='guide_extension_mm'
        values={key:5}
        state=dict(attempts=[values],embedded_trials={'guide_margin_mm':5},events=[])
        self.assertEqual(flow.effective_candidate(state,values),{'guide_margin_mm':5})
        self.assertNotIn(flow.effective_candidate(state,values,{key}),flow.effective_attempts(state))
        state['attempts'].append(dict(values))
        state['events'].append(dict(event='parameter_retry',attempt=2,parameter=key))
        state['parameter_sources']={key:'revision'}
        self.assertEqual(flow.effective_attempts(state),[{'guide_margin_mm':5},values])
        self.assertEqual(flow.effective_candidate(state,values),values)
        self.assertEqual(state['attempts'],[{key:5},{key:5}])

    def test_trim_plan_uses_geometry_not_recorded_directions(self):
        from ai_cad.steering_wheel.design_parameters import guide_trim_plan
        from ai_cad.steering_wheel.inputs import InputSelectionError
        basis=dict(origin_mm=[0,0,0],y=[0,1,0])
        guides=self.parameters['guides']
        for name,spec in guides.items():
            spec['edges'].reverse()
            for edge in spec['edges']:
                points=edge['samples_mm']
                edge['samples_mm']=points[6:]+points[3:6]+points[:3]
            if spec['extension']:
                spec['extension']['boundary_end'] ^= 1
            for cut in spec['cuts']:
                cut['orientation'] *= -1
                cut['reverse'] = not cut['reverse']
        plan=guide_trim_plan(basis,guides)
        self.assertEqual(plan['twelve']['retained_interval'],[0,.6])
        self.assertEqual(plan['six']['retained_interval'],[.4,1])
        self.assertEqual(plan['nine']['retained_interval'],[.2,.8])
        self.assertEqual(guides['six']['extension']['boundary_end'],1)
        self.assertEqual(guides['twelve']['extension']['boundary_end'],0)
        self.assertEqual(guide_trim_plan(dict(basis,y=[0,-1,0]),guides),plan)
        guides['nine']['cuts'][0]['ratio']=.9
        with self.assertRaises(ValueError):
            guide_trim_plan(basis,guides)
        guides['nine']['cuts'][0]['ratio']=.3
        guides['twelve']['edges']=[dict(samples_mm=[0,-1,3,0,-1,2,0,-1,1],length_mm=2.)]
        with self.assertRaises(InputSelectionError):
            guide_trim_plan(basis,guides)

    def test_trim_report_distinguishes_retained_arc_from_chord(self):
        from ai_cad.steering_wheel.design_parameters import current_records
        from ai_cad.engineering_report import design_lines
        step=dict(id='rim_guides',output='part')
        guides={'six':dict(retained_interval=[.4,1],trimmed_length_mm=60,extended_length_mm=100),
                'nine':dict(retained_interval=[.3,.8],trimmed_length_mm=40,extended_length_mm=80)}
        out=dict(sha256='a'*64,measurements=dict(reopened_verified=True,guides=guides),
                 design_decision=dict(trim_plan={'six':{'start_index':1},'nine':{'start_index':0}}))
        state=dict(flow={'steps':[step]},outputs={'part':out})
        lines=list(design_lines(current_records(state)))
        self.assertIn('从跨面端起算',lines[0])
        self.assertIn('0 至 60 mm',lines[0])
        self.assertIn('24 至 64 mm',lines[1])
        guides['six'].update(raw_length_mm=95,trim_reference='source',trimmed_length_mm=62)
        text=next(design_lines(current_records(state)))
        for phrase in ('0 至 57 mm','另含外推 5 mm','重开实测段长 62 mm'):
            self.assertIn(phrase,text)
        out['measurements']['reopened_verified']=False
        self.assertFalse(list(design_lines(current_records(state))))

    def test_one_cut_can_split_both_clock_chains_before_extraction(self):
        from ai_cad.steering_wheel.inputs import InputSelectionError
        from tests.cad.verify_geometry_variants import final_guide_edges
        def edge(a,b):
            return dict(length_mm=abs(a-b)*2**.5, samples_mm=[0,a,a, 0,(a+b)/2,(a+b)/2, 0,b,b])
        def portion(a,b,sign):
            row = edge(a,b)
            row['samples_mm'][1::3] = [sign*y for y in row['samples_mm'][1::3]]
            return row
        groups = {'twelve':[portion(12,10,-1),portion(8,10,-1),portion(8,6,-1),portion(6,4,-1)],
                  'nine':[edge(3,1),edge(1,-1),edge(-1,-3)],
                  'six':[edge(-4,-6),edge(-6,-8),edge(-10,-8),edge(-10,-12)]}
        pool = list(reversed([e for rows in groups.values() for e in rows]))
        self.assertEqual(final_guide_edges(portion(12,8,-1),pool,-10),groups['twelve'][:2])
        self.assertEqual(final_guide_edges(edge(-8,-12),pool,-10),groups['six'][-2:])
        for key, edges in groups.items():
            self.parameters['guides'][key]['edges'] = edges
        rim_guides.validate(self.parameters)
        found = rim_guides.bind_surface_selections(self.parameters,pool)
        for key,indices in found.items():
            self.assertEqual([pool[i] for i in indices],groups[key])
        for item in groups['twelve'][:2]+groups['six'][-2:]:
            for invalid in ([e for e in pool if e!=item],pool+[item]):
                with self.assertRaises(InputSelectionError):
                    rim_guides.bind_surface_selections(self.parameters,invalid)

    def test_split_chain_orientation_uses_free_ends_not_edge_enumeration(self):
        from ai_cad.guide_chain import chain_geometry
        def segment(a, b):
            return {'samples_mm':[0,0,a,0,0,(a+b)/2,0,0,b], 'length_mm':abs(b-a)}
        bottom, top = segment(0,4), segment(10,4)
        ordered,tips=chain_geometry([bottom,top])
        self.assertEqual(ordered,[top,bottom])
        self.assertEqual(tips,chain_geometry([segment(0,10)])[1])
        self.assertEqual(rim_guides._orientation(segment(10,0)['samples_mm'],tips),1)
        with self.assertRaisesRegex(ValueError,'端点'):
            rim_guides._orientation(segment(9,-1)['samples_mm'],tips)
        with self.assertRaisesRegex(ValueError,'等高'):
            chain_geometry([{'samples_mm':[0,0,0,0,1,0,0,2,0]}])

    def test_reverse_native_extract_requires_verified_inverse(self):
        doc,support,raw=Mock(),Mock(),Mock()
        factory=doc.Part.HybridShapeFactory
        inverse=factory.AddNewInverse.return_value
        forward=[0,0,10,0,0,5,0,0,0]
        backward=[0,0,0,0,0,5,0,0,10]
        tips=[forward[:3],forward[6:]]
        with patch.object(rim_guides,'_values',side_effect=[backward,forward]):
            self.assertEqual(rim_guides._oriented(doc,support,'nine',raw,tips,True),(inverse,True))
        factory.AddNewInverse.assert_called_once_with(doc.Part.CreateReferenceFromObject.return_value,-1)
        support.AppendHybridShape.assert_called_once_with(inverse)
        with patch.object(rim_guides,'_values',side_effect=[backward,backward]):
            with self.assertRaisesRegex(ValueError,'反向后'):
                rim_guides._oriented(doc,support,'nine',raw,tips)
        factory.AddNewInverse.assert_called_once()

    def test_equal_length_wrong_trim_end_fails_readback(self):
        doc=Mock()
        spec=copy.deepcopy(self.parameters['guides']['nine'])
        spec['edges']=[{'length_mm':10,'samples_mm':[0,0,10,0,0,5,0,0,0]}]
        specs={'surface_path':self.parameters['surface_path'],'guides':{'nine':spec}}
        shapes={name:Mock() for name in ('nine_Extract','nine_Trimmed','nine_Cut1','nine_Cut2')}
        doc.Part.HybridBodies.Item.return_value.HybridShapes.Item.side_effect=shapes.__getitem__
        doc.Part.CreateReferenceFromObject.side_effect=lambda x:x
        doc.GetWorkbench.return_value.GetMeasurable.side_effect=lambda x:x
        doc.Part.IsUpToDate.return_value=True
        raw,trim=shapes['nine_Extract'],shapes['nine_Trimmed']
        raw.Length=10
        raw.GetNbConstraints.return_value=1
        raw.samples=spec['edges'][0]['samples_mm']
        trim.Length=6
        trim.GetNbCuttingElem.return_value=2
        trim.samples=[0,0,8,0,0,5,0,0,2]
        for i,z in enumerate([8,2],1):
            point=shapes['nine_Cut'+str(i)]
            point.samples=[0,0,z]
            point.Orientation=1
            point.Ratio.Value=spec['cuts'][i-1]['ratio']
        with patch.object(rim_guides,'_values',side_effect=lambda obj,*_:obj.samples):
            measured=rim_guides.measure(doc,specs)
            self.assertFalse(measured['guides']['nine']['inverted'])
            trim.samples=[0,0,9,0,0,6,0,0,3]
            with self.assertRaisesRegex(ValueError,'端点'):
                rim_guides.measure(doc,specs)
            raw.GetNbConstraints.return_value=2
            with self.assertRaisesRegex(ValueError,'约束数'):
                rim_guides.measure(doc,specs)

    def test_saved_guides_are_closed_and_reopened_before_publication(self):
        from ai_cad.steering_wheel import cad_execution
        initial={'guides':{'nine':{'inverted':False,'raw_length_mm':10.,'extended_length_mm':10.,
                 'trimmed_length_mm':6.,'samples_mm':[0,0,8,0,0,5,0,0,2]}},'up_to_date':1}
        for wrong in (False,True):
            with self.subTest(wrong=wrong),tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                path=root/'out.CATPart'
                (root/'basis.CATPart').write_bytes(b'basis')
                app=Mock()
                first,second=Mock(FullName=str(path)),Mock(FullName=str(path))
                first.Save.side_effect=lambda:path.write_bytes(b'updated')
                def opened(_):
                    if first.Close.called:
                        return second
                    return first
                app.Documents.Open.side_effect=opened
                initial['edge_preflight']={'candidate_count':1,'guide_counts':{'nine':1},'boundary_counts':{}}
                after=copy.deepcopy(initial)
                del after['edge_preflight']
                if wrong:after['guides']['nine']['samples_mm']=[0,0,2,0,0,5,0,0,8]
                args=(root,{'operation':'rim_guides'},self.parameters,{'source':{'file':'basis.CATPart', 'sha256': hashlib.sha256((root/'basis.CATPart').read_bytes()).hexdigest()}},path)
                with patch.object(cad_execution.cad_session,'connect',return_value=app), \
                     patch.object(rim_guides,'create',return_value=initial), \
                     patch.object(rim_guides,'measure',return_value=after) as read:
                    if wrong:
                        with self.assertRaisesRegex(ValueError,'方向改变'):
                            cad_execution.execute(*args)
                    else:
                        _,out=cad_execution.execute(*args)
                        self.assertTrue(out['reopened_verified'])
                        self.assertEqual(out['edge_preflight'],initial['edge_preflight'])
                    read.assert_called_once_with(second,self.parameters)
                first.Close.assert_called_once()
                second.Close.assert_called_once()
                second.Save.assert_not_called()

    def test_intervals_preserve_middle_and_reverse_end(self):
        rim_guides.validate(self.parameters)
        intervals={key:rim_guides._interval(spec['cuts']) for key,spec in self.parameters['guides'].items()}
        self.assertEqual(intervals,{'twelve':(0,0.6),'nine':(0.2,0.8),'six':(0.4,1)})
        with self.assertRaisesRegex(ValueError,'no retained interval'):
            rim_guides._interval([{'ratio':0.8,'reverse':False,'orientation':-1},
                                  {'ratio':0.2,'reverse':False,'orientation':1}])

    def test_edge_match_rejects_ambiguity_and_untrimmed_extension(self):
        edge={'length_mm':10,'samples_mm':[0,0,0, 0,5,0, 0,10,0]}
        reverse={**edge,'samples_mm':[0,10,0, 0,5,0, 0,0,0]}
        self.assertEqual(match_edge(edge,[reverse]),0)
        for candidates in ([edge,reverse],[{**edge,'length_mm':15}]):
            with self.assertRaisesRegex(ValueError,'one actual A-surface edge'):
                match_edge(edge,candidates)

    def test_outside_tolerance_competitor_and_nonfinite_measurement(self):
        edge={'length_mm':10,'samples_mm':[0,0,0,0,5,0,0,10,0]}
        competitor={**edge,'samples_mm':[0,10,0,0.00002,5,0,0,0,0]}
        self.assertEqual(match_edge(edge,[competitor,edge]),1)
        for broken in (dict(edge,length_mm=float('nan')),dict(edge,samples_mm=[float('nan')]*9)):
            with self.assertRaisesRegex(ValueError,'found 0'):
                match_edge(edge,[broken])

    def test_undeclared_or_invalid_geometry_policy_rejected(self):
        invalid=copy.deepcopy(self.parameters)
        invalid['guides']['twelve']['extension']['length_mm']=float('nan')
        with self.assertRaises(ValueError):rim_guides.validate(invalid)
        invalid=copy.deepcopy(self.parameters)
        invalid['guides']['nine']['constraint']['distance_active']=1
        with self.assertRaises(ValueError):rim_guides.validate(invalid)

    def test_extension_rebuild_keeps_this_run_basis(self):
        steps=flow.ordered_steps(self.definition)
        self.assertEqual(steps[-1]['inputs']['source'],steps[-2]['output'])
        plan=flow.rebuild_plan(self.definition,{'guide_extension_mm'},[s['id'] for s in steps])
        self.assertEqual(plan['execute'],['rim_guides', 'section9_offset', 'section9_profile', 'section_sources', 'section12_offsets', 'section12_profile', 'section6_offsets', 'section6_profile', 'rim_segments', 'rim_end_sections', 'rim_bridges', 'rim_finish'])
        self.assertIn('origin',plan['retained'])

    def test_editable_reference_keeps_limits_and_excludes_search_suffix(self):
        payload='Edge:(Face:(Brp:(GSMBiDim.1;%42);None:();Cf14:());None:(Limits1:(x);Limits2:(y));Cf14:())'
        converted=rim_guides._editable_edge_name('Selection_REdge:('+payload+';GSMBiDim.1;Z0;G10454)')
        self.assertIn(payload,converted)
        self.assertIn('WithPermanentBody',converted)
        self.assertNotIn('G10454',converted)
        with self.assertRaises(ValueError):rim_guides._editable_edge_name('Selection_REdge:(Edge:(broken')


if __name__=='__main__':unittest.main()
