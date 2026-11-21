import unittest
from copy import deepcopy
from projects.steering_wheel import flow,runtime
from pathlib import Path

class SpokeLayoutTests(unittest.TestCase):
    def definition(self,mode='double',six=True,mirror=True):
        f=runtime.read(Path(__file__).parent/'fixtures/steering_integrated_flow.json')
        spec=deepcopy(next(s['parameters'] for s in f['steps'] if s['id']=='spoke'))
        f['parameters']['second_thickness']={'default':8.4,'min':8,'max':12,'unit':'mm'}
        second=deepcopy(spec);second['thickness_mm']={'parameter':'second_thickness'}
        config={'side_mode':mode,'mirror_side':mirror,'six_spoke_enabled':six,'side_spokes':[spec] if mode=='single' else [spec,second]}
        if six:config['six_spoke']=deepcopy(spec)
        f['steps']=[f['steps'][0],{'id':'layout','operation':'spoke_layout','inputs':{'basis':'basis'},'output':'spokes','parameters':config,'requires_confirmation':True}]
        return f

    def test_all_layouts_use_explicit_geometry_and_preserve_source(self):
        for mode in ['single','double']:
            for six in [False,True]:
                for mirror in [False,True]:
                    with self.subTest(mode=mode,six=six,mirror=mirror):
                        f=self.definition(mode,six,mirror);before=deepcopy(f)
                        expanded=flow.expand_spoke_layouts(f);steps=flow.ordered_steps(expanded)
                        self.assertEqual(f,before)
                        self.assertEqual(sum(s['operation']=='spoke' for s in steps),(1 if mode=='single' else 2)+six)
                        self.assertEqual(sum(s['operation']=='mirror' for s in steps),(1 if mode=='single' else 2)*mirror)
                        self.assertEqual(steps[-1]['output'],'spokes')
                        self.assertTrue(steps[-1]['requires_confirmation'])
                        self.assertEqual(expanded,flow.expand_spoke_layouts(expanded))

    def test_second_spoke_parameter_preserves_first_and_six(self):
        f=flow.expand_spoke_layouts(self.definition())
        plan=flow.rebuild_plan(f,['second_thickness'],[s['id'] for s in f['steps']])
        self.assertEqual(plan['execute'],['layout_side_2','layout_side_2_mirror','layout'])
        self.assertIn('layout_six',plan['retained'])
        self.assertIn('layout_side_1_mirror',plan['retained'])
        description=flow.describe(self.definition())
        self.assertEqual(description['spoke_layouts']['layout']['side_mode'],'double')
        self.assertEqual(description['parameter_effects']['second_thickness']['affected_steps'],plan['execute'])

    def test_missing_geometry_and_switches_rejected_before_run_creation(self):
        f=self.definition()
        variants=[]
        for key in ['side_mode','mirror_side','six_spoke_enabled','side_spokes','six_spoke']:
            bad=deepcopy(f);del bad['steps'][-1]['parameters'][key];variants.append(bad)
        bad=deepcopy(f);bad['steps'][-1]['parameters']['side_spokes'][0]['sections'][0]['width_mm']=None;variants.append(bad)
        for bad in variants:
            with self.assertRaises(ValueError):flow.expand_spoke_layouts(bad)

    def test_surface_layout_assembles_locators_then_cuts_before_mirror(self):
        f=self.definition('single',False,True)
        f['external_objects']={name:{} for name in ['boundaries','locator1','locator2','locator3']}
        f['steps'].insert(1,{'id':'tool','operation':'baffle','inputs':{'basis':'basis'},
                            'output':'tool_part','parameters':{'thickness_mm':{'parameter':'second_thickness'}}})
        f['steps'][-1]['parameters']['side_spokes']=[{
            'construction':'surface','source':'boundaries',
            'locator_parts':{'1':'locator1','2':'locator2','3':'locator3'},
            'parameters':{'connections':{'4':[], '5':[]},'join_tolerance_mm':.001},
            'cutting_tool':'tool_part'}]
        expanded=flow.expand_spoke_layouts(f);ordered=flow.ordered_steps(expanded)
        self.assertEqual([s['operation'] for s in ordered],
                         ['datum','baffle','surface_spoke','combine','subtract','mirror'])
        self.assertEqual(ordered[-1]['inputs']['source'],'layout_side_1_cut_part')
        self.assertEqual(ordered[-3]['inputs']['locator_2'],'locator2')
        plan=flow.rebuild_plan(expanded,['second_thickness'],[s['id'] for s in ordered])
        self.assertEqual(plan['execute'],['tool','layout_side_1_cut','layout'])
        self.assertIn('layout_side_1',plan['retained'])
        self.assertIn('layout_side_1_assemble',plan['retained'])
        del f['steps'][-1]['parameters']['side_spokes'][0]['locator_parts']['2']
        with self.assertRaisesRegex(ValueError,'locator'):flow.expand_spoke_layouts(f)

    def test_surface_demo_cannot_be_used_as_business_workflow(self):
        f=runtime.read(Path(__file__).parent/'fixtures/steering_surface_demo_flow.json')
        expanded=flow.expand_spoke_layouts(f)
        ordered=flow.ordered_steps(expanded)
        operations=[s['operation'] for s in ordered]
        self.assertIn('surface_spoke_demo',operations)
        self.assertNotIn('spoke',operations)
        f['fixture_only']=False
        with self.assertRaisesRegex(ValueError,'fixture_only'):
            runtime.start(f,{},'unused-fixture-guard')

if __name__=='__main__':unittest.main()
