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
            (folder / 'output.CATPart').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Persisted asset'):
                app.model_context('a' * 32)


if __name__ == '__main__':
    unittest.main()
