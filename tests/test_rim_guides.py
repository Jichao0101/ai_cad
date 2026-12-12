import copy
import json
import unittest
from pathlib import Path
from ai_cad.guide_chain import match_edge
from ai_cad.steering_wheel import rim_guides,flow


class RimGuideTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]
        self.definition=json.loads((root/'src/ai_cad/steering_wheel/workflows/reference_rim_guides_flow.json').read_text(encoding='utf-8'))
        self.parameters=flow.resolve(next(s for s in self.definition['steps'] if s['id']=='rim_guides')['parameters'],{'guide_extension_mm':5})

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
