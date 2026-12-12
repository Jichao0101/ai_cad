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
