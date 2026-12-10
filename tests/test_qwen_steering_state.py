"""模型上下文由服务核验保存证据，省略原始输入路径。"""
import tempfile
import unittest
from pathlib import Path
from ai_cad.application import Application, save
from ai_cad.steering_wheel import runtime


class ModelStateTests(unittest.TestCase):
    def test_saved_output_evidence_and_source_metadata_omission(self):
        with tempfile.TemporaryDirectory() as name:
            app = Application(name, {})
            self.addCleanup(app.close)
            task = Path(name) / ('a' * 32)
            folder = task / 'runtime' / 'sample'
            folder.mkdir(parents=True)
            save(task / 'task.json', {'workflow': 'sample', 'runtime_root': str(task / 'runtime')})
            for file in ['input.CATPart', 'output.CATPart', 'report.json']:
                (folder / file).write_bytes(b'protocol fixture')
            state = {'run_id': 'sample', 'status': 'completed', 'flow': {'steps': [{'output': 'built'}, {'output': 'report'}]},
                'outputs': {key: {'file': file, 'sha256': runtime.digest(folder / file), 'measurements': {},
                                 'input_manifest': {'path': 'private-source'}}
                            for key, file in [('source', 'input.CATPart'), ('built', 'output.CATPart'), ('report', 'report.json')]}}
            state['engineering_report'] = {'ds_status':'not_evaluated','results':[{
                'id':'Q04','name':'12点包覆','status':'not_implemented','measurement_status':'measured',
                'reason':'向内方向及最终轮廓余量尚未定义','next_action':'确认容许域后实现检查',
                'rule_results':[{'id':'Q04.offset_1','source_cells':'W42','actual_mm':-6.2,
                                 'target_mm':-6.2,'status':'passed','file':'private-rule-file'}],
                'measurement_evidence':[{'file':'private-model.CATPart','measurement':{'reason':'private COM error'}}]}]}
            state['engineering_report']['scope_gaps']=[{'subject':'时钟弹簧','status':'not_implemented'}]
            save(folder / 'state.json', state)
            result = app.model_context('a' * 32)['state']
            self.assertEqual(result['saved_cad_outputs'], ['built'])
            self.assertNotIn('private-source', str(result))
            self.assertNotIn('input.CATPart', str(result))
            self.assertEqual(result['engineering_checks']['results'][0]['status'],'not_implemented')
            self.assertEqual(result['engineering_checks']['results'][0]['measurement_status'],'measured')
            self.assertEqual(result['engineering_checks']['ds_status'],'not_evaluated')
            self.assertEqual(result['engineering_checks']['scope_gaps'],state['engineering_report']['scope_gaps'])
            self.assertNotIn('private-model',str(result))
            self.assertNotIn('private COM error',str(result))
            rule = result['engineering_checks']['results'][0]['rule_results'][0]
            self.assertEqual(rule['actual_mm'],-6.2)
            self.assertEqual(rule['source_cells'],'W42')
            self.assertNotIn('private-rule-file',str(result))
            (folder / 'output.CATPart').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Persisted asset'):
                app.model_context('a' * 32)

    def test_profile_diagnosis_is_scoped_and_does_not_forward_arbitrary_text(self):
        with tempfile.TemporaryDirectory() as name:
            app=Application(name,{})
            self.addCleanup(app.close)
            task=Path(name)/('c'*32);folder=task/'runtime'/'run';folder.mkdir(parents=True)
            save(task/'task.json',{'workflow':'sample','runtime_root':str(task/'runtime')})
            (folder/'part.CATPart').write_bytes(b'protocol fixture')
            measurement={'profile_geometry_valid':0,'profile_geometry_reason':'Self-intersecting section profile',
                         'vertices_mm':[[1,2]],'error':'private COM path'}
            state={'run_id':'run','status':'check_failed','outputs':{'section':{
                'file':'part.CATPart','sha256':runtime.digest(folder/'part.CATPart'),'measurements':measurement}},
                'flow':{'steps':[{'id':'profile','operation':'section_profile','output':'section'}]},
                'check':{'step':'profile','results':[{'id':'profile-valid','measurement':'profile_geometry_valid',
                    'actual':0,'minimum':1,'passed':False,'source':'Technical profile validity; not DS','file':'private report'}]}}
            for reason,code in [('Self-intersecting section profile','self_intersection'),
                                ('Degenerate polygon edge','degenerate_edge'),('Degenerate polygon area','degenerate_area')]:
                measurement['profile_geometry_reason']=reason;save(folder/'state.json',state)
                result=app.model_context('c'*32)['state']
                self.assertEqual(result['check']['diagnosis']['code'],code)
                self.assertEqual(result['check']['diagnosis']['output'],'section')
                self.assertEqual(result['check']['results'][0]['source'],'Technical profile validity; not DS')
                self.assertNotIn('private',str(result));self.assertNotIn('vertices_mm',str(result))
            for reason,status,operation in [('private arbitrary exception','check_failed','section_profile'),
                                            ('Self-intersecting section profile','execution_error','section_profile'),
                                            ('Self-intersecting section profile','check_failed','datum')]:
                measurement['profile_geometry_reason']=reason;state['status']=status
                state['flow']['steps'][0]['operation']=operation
                save(folder/'state.json',state)
                result=app.model_context('c'*32)['state']
                self.assertNotIn('diagnosis',result['check']);self.assertNotIn('private',str(result))

    def test_recovery_context_filters_parameters_and_preserves_unknown_business_ranges(self):
        with tempfile.TemporaryDirectory() as name:
            app=Application(name,{})
            self.addCleanup(app.close)
            task=Path(name)/('b'*32);folder=task/'runtime'/'run';folder.mkdir(parents=True)
            save(task/'task.json',{'workflow':'sample','runtime_root':str(task/'runtime')})
            state={'run_id':'run','status':'check_failed','revision':2,'outputs':{},'completed':['first'],
                   'parameters':{'width':2,'other':3},'attempts':[{'width':2,'other':3}],
                   'check':{'step':'first','results':[{'id':'width-check','actual':2,'minimum':3,'passed':False}]},
                   'flow':{'max_attempts':2,'external_objects':{},'parameters':{'width':{'default':2,'min':1,'max':5,'unit':'mm'},'other':{'default':3}},
                           'steps':[{'id':'first','operation':'test','inputs':{},'output':'one','parameters':{'width':{'parameter':'width'}}},
                                    {'id':'second','operation':'test','inputs':{},'output':'two','parameters':{'value':{'parameter':'other'}}}]}}
            save(folder/'state.json',state)
            context=app.model_context('b'*32)['state']['decision_context']
            self.assertEqual(set(context['adjustable_parameters']),{'width'})
            self.assertEqual(context['adjustable_parameters']['width']['business_range_status'],'not_provided')
            self.assertEqual(context['remaining_attempts'],1)
            self.assertIn('propose_single_parameter_change',context['allowed_actions'])
            self.assertNotIn('confirm_stage',context['allowed_actions'])
            self.assertFalse(context['check_rules_mutable'])
            for status in ('execution_error','interrupted_unknown','running'):
                state['status']=status;save(folder/'state.json',state)
                self.assertEqual(app.model_context('b'*32)['state']['decision_context']['adjustable_parameters'],{})
            state['status']='waiting_confirmation';state['attempts']*=2;save(folder/'state.json',state)
            context=app.model_context('b'*32)['state']['decision_context']
            self.assertEqual(context['remaining_attempts'],0)
            self.assertNotIn('propose_single_parameter_change',context['allowed_actions'])
            self.assertIn('confirm_stage',context['allowed_actions'])


if __name__ == '__main__':
    unittest.main()
