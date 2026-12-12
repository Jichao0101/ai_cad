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


if __name__ == '__main__': unittest.main()
