import copy
import json
import unittest
from pathlib import Path
from ai_cad.steering_wheel import section_sources


class SectionSourcesTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]
        flow = json.loads((self.root/'src/ai_cad/steering_wheel/workflows/reference_rim_guides_flow.json').read_text(encoding='utf-8'))
        self.parameters = next(s['parameters'] for s in flow['steps'] if s['operation']=='section_sources')

    def test_registered_flows_preserve_sample_selectors_explicitly(self):
        oracle = json.loads((self.root/'tests/fixtures/section_sources_sample.json').read_text(encoding='utf-8'))['curves']
        for name in ('reference_rim_guides', 'reference_rim_baffle', 'reference_generated_armature'):
            flow = json.loads((self.root/f'src/ai_cad/steering_wheel/workflows/{name}_flow.json').read_text(encoding='utf-8'))
            parameters = next(s['parameters'] for s in flow['steps'] if s['operation']=='section_sources')
            section_sources.validate(parameters)
            self.assertEqual(parameters['curves'], oracle)
            steps = {s['id']:s for s in flow['steps']}
            self.assertEqual(steps['section12_offsets']['inputs']['source'],steps['section_sources']['output'])
            self.assertEqual(steps['section6_offsets']['inputs']['section_sources'],steps['section_sources']['output'])

    def test_reopened_curve_direction_checked_before_offset_sketch_or_native_command(self):
        from ai_cad.steering_wheel import section_pair_offsets as offsets
        from unittest.mock import Mock, patch
        for clock in ('12', '6'):
            parameters = dict(clock=clock,axis_path=[{}])
            if clock=='12':
                parameters['wrap_layers_mm'] = dict(leather=1,mat=2,foam=3)
            else:
                parameters['offsets_mm'] = [1]*5
            expected = self.parameters['curves']
            document = Mock()
            document.Part.CreateReferenceFromObject.side_effect = lambda curve: curve
            document.GetWorkbench.return_value.GetMeasurable.side_effect = lambda ref:ref
            objects = [Mock()]
            for i in range(1,6):
                spec = expected[f'Section{clock}Source{i}']
                obj = Mock(Length=spec['length_mm'],points=spec['samples_mm'])
                objects.append(obj)
            points = objects[3].points
            objects[3].points = points[6:]+points[3:6]+points[:3]
            with self.subTest(clock=clock), patch.object(offsets,'resolve_object',side_effect=objects), patch.object(
                    section_sources,'_values',side_effect=lambda ref,*args:ref.points), patch.object(
                    offsets.native_bridge,'create_internal_section_offset') as native:
                with self.assertRaisesRegex(ValueError,f'Section{clock}Source3'):
                    offsets.create(document,parameters,Path('unused'),expected)
                native.assert_not_called()
                document.Part.HybridBodies.Add.assert_not_called()

    def test_offsets_consume_same_run_intersection_record_and_reject_changed_input(self):
        import tempfile
        from contextlib import nullcontext
        from unittest.mock import Mock, patch
        from ai_cad.steering_wheel import cad_execution as cad, flow, runtime
        definition = runtime.read(self.root/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json')
        defaults = {k:v['default'] for k,v in definition['parameters'].items()}
        with tempfile.TemporaryDirectory() as tmp, patch.object(cad.cad_session,'connect'), patch.object(
                cad,'acquire_document',return_value=nullcontext(Mock())) as opened, patch.object(
                cad,'save_document'), patch.object(cad.section_pair_offsets,'create',side_effect=lambda *a:{}) as create, patch.object(
                cad.section_pair_offsets,'read_reopened',side_effect=lambda *a:{'reopened_verified':True}) as reopened:
            folder = Path(tmp)
            def record(name, measurements):
                (folder/name).write_bytes(name.encode())
                return dict(file=name,sha256=runtime.digest(folder/name),measurements=measurements)
            curves = copy.deepcopy(self.parameters['curves'])
            curves['Section6Source4']['length_mm'] += .05
            reference = record('sections.CATPart',dict(up_to_date=1,curves=curves))
            profile = record('profile.CATPart',dict(curves=[]))
            outputs = {'section_sources_part':reference,'section12_profile_part':profile}
            for step in flow.ordered_steps(definition):
                if step['operation']!='section_pair_offsets':
                    continue
                inputs = {key:outputs[value] for key,value in step['inputs'].items()}
                parameters = flow.resolve(step['parameters'],defaults)
                _,result = cad.execute(folder,step,parameters,inputs,folder/step['id'])
                self.assertEqual(result['section_sources_sha256'],reference['sha256'])
                self.assertEqual(create.call_args.args[-1],curves)
                self.assertEqual(reopened.call_args.args[-2],curves)
                self.assertTrue(result['reopened_verified'])
                for key,item in inputs.items():
                    with self.subTest(clock=parameters['clock'],key=key):
                        changed = {**inputs,key:dict(item,sha256='wrong')}
                        with self.assertRaisesRegex(ValueError,'运行记录不符'):
                            cad.execute(folder,step,parameters,changed,folder/(step['id']+key))
            self.assertEqual(opened.call_count,4)
            self.assertEqual(reopened.call_count,2)
            self.assertEqual(create.call_count,2)

    def test_missing_explicit_selection_rejected_before_document_access(self):
        parameters = copy.deepcopy(self.parameters); del parameters['curves']
        with self.assertRaisesRegex(ValueError, 'explicit curves'):
            section_sources.create(None, parameters)

    def test_changed_geometry_is_allowed_but_roles_and_finite_values_required(self):
        changed = copy.deepcopy(self.parameters)
        for edge in changed['curves'].values():
            edge['length_mm'] *= 1.01
            edge['samples_mm'] = [v*1.01 for v in edge['samples_mm']]
        section_sources.validate(changed)
        for key, value in [('length_mm', float('nan')), ('samples_mm', [0]*6), ('length_mm', -1)]:
            invalid = copy.deepcopy(changed); invalid['curves']['Section12Source1'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): section_sources.validate(invalid)
        del changed['curves']['Section6Source5']
        with self.assertRaisesRegex(ValueError, 'five curves'): section_sources.validate(changed)

    def test_directed_readback_rejects_reverse_shift_and_nonfinite_measurements(self):
        curves = self.parameters['curves']
        section_sources.verify_directed_curves(curves, copy.deepcopy(curves))
        for change in ('reverse', 'middle', 'length', 'nan'):
            actual = copy.deepcopy(curves)
            edge = actual['Section6Source3']
            points = edge['samples_mm']
            if change == 'reverse':
                edge['samples_mm'] = points[6:]+points[3:6]+points[:3]
            elif change == 'middle':
                points[4] += .1
            elif change == 'length':
                edge['length_mm'] += .1
            else:
                points[0] = float('nan')
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'Section6Source3'):
                section_sources.verify_directed_curves(curves, actual)

    def test_same_curve_cannot_fill_two_roles_even_with_reversed_samples(self):
        curves = copy.deepcopy(self.parameters['curves'])
        edge = copy.deepcopy(curves['Section12Source1'])
        points = edge['samples_mm']
        edge['samples_mm'] = points[6:9]+points[3:6]+points[:3]
        curves['Section6Source5'] = edge
        with self.assertRaisesRegex(ValueError, 'same curve'):
            section_sources.validate_curves(curves)


class CurrentSectionIdentity(unittest.TestCase):
    def setUp(self):
        def edge(a,b):
            return dict(length_mm=math.dist(a,b),samples_mm=[*a,*[(x+y)/2 for x,y in zip(a,b)],*b])
        import math
        self.observation=dict(frame9=[0,0,0,0,1,0,0,0,1],extremes_uv_mm={'12':[-10,2],'6':[10,2]})
        self.curves={}
        for clock,sign in [('12',-1),('6',1)]:
            points=[(x*sign,0,z) for x,z in [(10,2),(9,3),(8,3),(7,2),(8,1),(9,1)]]
            for index,slot in enumerate([3,0,5,4,2] if sign<0 else [0,5,4,3,2],1):
                self.curves[f'Section{clock}Source{index}']=edge(points[slot],points[(slot+1)%6])

    @staticmethod
    def flip(edge):
        points=edge['samples_mm']
        edge['samples_mm']=points[-3:]+points[3:6]+points[:3]

    def test_reference_end_follows_extreme_not_curve_start(self):
        pool=copy.deepcopy(self.curves)
        self.flip(pool['Section12Source2'])
        candidates=list(reversed(pool.values()))
        indices,flipped=section_sources.bind_candidates(self.curves,candidates,self.observation)
        self.assertEqual(flipped,['Section12Source2'])
        actual={name:candidates[i] for name,i in indices.items()}
        result=section_sources.placement_binding(actual,self.observation)
        self.assertEqual(result['Section12Source2'],1)
        with self.assertRaises(section_sources.InputSelectionError):
            section_sources.bind_candidates(self.curves,candidates)
        self.flip(pool['Section6Source1'])
        with self.assertRaisesRegex(section_sources.InputSelectionError,'Section6Source1'):
            section_sources.bind_candidates(self.curves,candidates,self.observation)

    def test_wrong_region_anchor_or_gap_rejected(self):
        for a,b in [('Section12Source2','Section12Source5'),('Section12Source1','Section6Source5')]:
            wrong=dict(self.curves)
            wrong[a],wrong[b]=wrong[b],wrong[a]
            with self.assertRaises(section_sources.InputSelectionError):
                section_sources.placement_binding(wrong,self.observation)
        self.curves['Section12Source2']['samples_mm'][1]=.0002
        with self.assertRaisesRegex(section_sources.InputSelectionError,'不相接'):
            section_sources.placement_binding(self.curves,self.observation)


if __name__ == '__main__': unittest.main()
