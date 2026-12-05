"""真实输入基准的依赖与恢复边界，不替代CAD保存重开。"""
import json
import unittest
from pathlib import Path
from ai_cad.steering_wheel import flow


class BasisFlowTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]
        self.definition=json.loads((root/'src/ai_cad/steering_wheel/workflows/reference_basis_flow.json').read_text(encoding='utf-8'))

    def test_basis_uses_only_isolated_design_inputs_and_upstream_seed(self):
        steps=flow.ordered_steps(self.definition)
        self.assertEqual([s['operation'] for s in steps],['design_inputs','native_symmetry','native_reference_distance','native_datum'])
        external=self.definition['external_objects']['design_source']['objects']
        self.assertEqual(len(external),6)
        self.assertTrue(all(path[0]['name']=='输入' for path in external.values()))
        self.assertEqual(steps[1]['inputs']['source'],steps[0]['output'])
        self.assertEqual(steps[3]['inputs']['source'],steps[2]['output'])
        self.assertEqual(steps[3]['parameters']['seed_path'][-1]['name'],'ClosestSurfacePoint')
        self.assertTrue(steps[3]['requires_confirmation'])

    def test_offset_change_retains_import_and_symmetry(self):
        steps=flow.ordered_steps(self.definition)
        plan=flow.rebuild_plan(self.definition,{'reference_offset_mm'},[s['id'] for s in steps])
        self.assertEqual(plan['retained'],['design_inputs','symmetry'])
        self.assertEqual(plan['execute'],['reference_distance','origin'])
        self.assertEqual(self.definition['parameters']['reference_offset_mm']['business_range_status'],'not_provided')


if __name__=='__main__':unittest.main()
