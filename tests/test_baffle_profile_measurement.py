"""辐板实际轮廓检查：有效约束状态不能替代形状和请求尺寸核对。"""
import copy
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from ai_cad.steering_wheel import reference_baffle,checks

class BaffleProfileMeasurementTests(unittest.TestCase):
    def setUp(self):
        self.vertices=[[0,45],[-35,45],[-65,21],[-65,-43],[-39,-66],[0,-66]]
        self.spec={'top_mm':45,'bottom_mm':66,'width_mm':65}
        self.definition=json.loads((Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json').read_text(encoding='utf-8'))
        self.step=next(s for s in self.definition['steps'] if s['operation']=='reference_baffle_profile')

    def document(self,vertices=None):
        vertices=copy.deepcopy(vertices or self.vertices);lines=[]
        for i,(a,b) in enumerate(zip(vertices,vertices[1:]+vertices[:1]),1):
            line=Mock();line.StartPoint=a;line.EndPoint=b;line.ReportName=i;line.Construction=False
            line._oleobj_.GetTypeInfo.return_value.GetDocumentation.return_value=('Line2D',)
            lines.append(line)
        sketch=Mock();sketch.Constraints.Count=12;sketch.Constraints.Item.return_value=SimpleNamespace(Status=0)
        sketch.GeometricElements.Count=6;sketch.GeometricElements.Item.side_effect=lambda i:lines[i-1]
        doc=Mock();doc.Part.IsUpToDate.return_value=True
        return doc,sketch,lines

    def test_reopened_profile_rejects_changed_solution_with_same_dimensions(self):
        doc,sketch,_=self.document()
        shifted = copy.deepcopy(self.vertices)
        shifted[1][0] += 1
        changed,second,_=self.document(shifted)
        with patch.object(reference_baffle,'_coordinates',side_effect=lambda p:p):
            first=reference_baffle.measure_profile(doc,sketch,self.spec)
            other=reference_baffle.measure_profile(changed,second,self.spec)
        self.assertTrue(all(row['passed'] for row in checks.evaluate(self.step,other)))
        self.assertEqual(reference_baffle.verify_profile_input(first,copy.deepcopy(first)),0)
        with self.assertRaisesRegex(ValueError,'顶点'):
            reference_baffle.verify_profile_input(first,other)
        with self.assertRaises(ValueError):
            reference_baffle.verify_profile_input(first,{**first,'unsatisfied_constraints':1})

    def test_fillet_rejects_duplicate_missing_and_mixed_sketch_edges(self):
        def edge(i,sketch=3):
            display = ''.join(f'Brp:(Pad.1;0:(Brp:(Sketch.{sketch};{k})))' for k in (i+1,i))
            return SimpleNamespace(DisplayName=display)
        edges=[edge(i) for i in range(1,5)]
        for order in (edges,edges[::-1]):
            corners=reference_baffle.fillet_corners(order+[edge(5)])
            self.assertIs(corners[(2,3)],edges[1])
        for invalid in (edges[:-1],edges+[edge(1)],edges[:-1]+[edge(4,7)]):
            with self.assertRaises(ValueError):
                reference_baffle.fillet_corners(invalid)

    def test_solved_dimensions_and_geometry_are_independently_checked(self):
        doc,sketch,_=self.document()
        with patch.object(reference_baffle,'_coordinates',side_effect=lambda p:p):
            measured=reference_baffle.measure_profile(doc,sketch,self.spec)
            self.assertTrue(all(r['passed'] for r in checks.evaluate(self.step,measured)))
            wrong=reference_baffle.measure_profile(doc,sketch,{**self.spec,'width_mm':66})
        self.assertEqual(wrong['unsatisfied_constraints'],0)
        self.assertEqual(wrong['profile_dimension_error_mm'],1)
        self.assertEqual([r['measurement'] for r in checks.evaluate(self.step,wrong) if not r['passed']],['profile_dimension_error_mm'])

    def test_mirrored_solution_does_not_pass_unsigned_width_check(self):
        doc,sketch,_=self.document([[-x,y] for x,y in self.vertices])
        with patch.object(reference_baffle,'_coordinates',side_effect=lambda p:p):
            result=reference_baffle.measure_profile(doc,sketch,self.spec)
        self.assertEqual(result['width_mm'],-65)
        self.assertEqual(result['profile_geometry_valid'],1)
        self.assertFalse(all(r['passed'] for r in checks.evaluate(self.step,result)))

    def test_self_intersection_has_shared_diagnosis_and_open_edges_fail(self):
        v=self.vertices;doc,sketch,lines=self.document([v[0],v[3],v[1],v[2],v[4],v[5]])
        with patch.object(reference_baffle,'_coordinates',side_effect=lambda p:p):
            result=reference_baffle.measure_profile(doc,sketch,self.spec)
        self.assertEqual(result['profile_geometry_valid'],0)
        self.assertEqual(checks.profile_diagnosis(self.step,result)['code'],'self_intersection')
        doc,sketch,lines=self.document();lines[0].EndPoint=[-34,45]
        with patch.object(reference_baffle,'_coordinates',side_effect=lambda p:p):
            result=reference_baffle.measure_profile(doc,sketch,self.spec)
        self.assertEqual(result['closed_max_error_mm'],1)
        self.assertFalse(all(r['passed'] for r in checks.evaluate(self.step,result)))

    def test_missing_ambiguous_and_nonfinite_measurements_are_technical_errors(self):
        for fault in ('duplicate','nonfinite','not_updated','count'):
            doc,sketch,lines=self.document()
            if fault=='duplicate':lines[1].ReportName=1
            elif fault=='nonfinite':lines[0].EndPoint=[float('nan'),45]
            elif fault=='not_updated':doc.Part.IsUpToDate.return_value=False
            else:sketch.Constraints.Count=11
            with self.subTest(fault=fault),patch.object(reference_baffle,'_coordinates',side_effect=lambda p:p),self.assertRaises(ValueError):
                reference_baffle.measure_profile(doc,sketch,self.spec)
