"""离线统计的分母、恢复代价和证据边界，使用合成状态。"""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from tools.evaluate_armature_runs import evaluate, fingerprint, engineering


class ArmatureEvaluationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        source = Path(__file__).parents[1]/'src/ai_cad/steering_wheel/workflows/reference_generated_armature_flow.json'
        self.definition = json.loads(source.read_text(encoding='utf8'))
        self.definition['external_objects'] = {k:{'sha256':hashlib.sha256(k.encode()).hexdigest()}
                                               for k in self.definition['external_objects']}
        self.definition['parameters'] = {'width':{'default':1,'freeze':{'at':'start','source':'fixture'}}}

    def run_file(self, name, status, version='A', value=1):
        folder = self.root/name
        folder.mkdir()
        state = dict(run_id=name, status=status, revision=2, parameters={'width':value},
                     attempts=[{'width':value}],flow=self.definition, flow_signature=fingerprint(self.definition),
                     execution_signature=version,executions=[],outputs={},confirmations={},check_reports={},completed=[])
        if status == 'completed':
            def store(filename, data):
                payload = data if isinstance(data,bytes) else json.dumps(data).encode()
                (folder/filename).write_bytes(payload)
                return dict(file=filename,sha256=hashlib.sha256(payload).hexdigest())
            outputs = state['outputs']
            for key in self.definition['external_objects']:
                outputs[key] = store(key+'.CATPart',key.encode())
            for step in self.definition['steps']:
                key = step['id']
                state['completed'].append(key)
                output = outputs[step['output']] = store(key+'.CATPart',key.encode())
                state['executions'].append(dict(step=key,attempt=1,phase='output_registered',**output))
                if step.get('checks'):
                    checks = dict(step=key,run_id=name,output=output,passed=True,results=[dict(passed=True)])
                    state['check_reports'][key] = dict(passed=True,**store(key+'-checks.json',checks))
                if step.get('requires_confirmation'):
                    report = dict(run_id=name,step=step,output=output,
                                  inputs={k:outputs[v] for k,v in step['inputs'].items()})
                    receipt = store(key+'-gate.json',report)
                    state['confirmations'][key] = dict(report=receipt['file'],fingerprint=receipt['sha256'])
        (folder/'state.json').write_text(json.dumps(state),encoding='utf8')
        return folder

    def test_cohorts_separate_frozen_inputs_and_exclude_waits_from_denominator(self):
        folders = [self.run_file(str(i),status) for i,status in enumerate(
            ['completed','execution_error','check_failed','waiting_confirmation'])]
        folders.extend([self.run_file('other','running','B'),self.run_file('new','running',value=2)])
        result = evaluate(folders)
        self.assertEqual(len(result['cohorts']),3)
        row = result['runs'][0]
        self.assertIsNone(row['selection_review'])
        self.assertEqual(row['engineering']['assessment'],'pending')
        self.assertEqual(result['cohorts'][row['cohort']]['technical_completion'],1/3)
        self.assertIsNone(result['cohorts'][result['runs'][-1]['cohort']]['technical_completion'])
        with self.assertRaises(ValueError):
            evaluate([folders[0],folders[0]])

    def test_invalid_receipts_cannot_support_completion(self):
        for i,filename in enumerate(['origin-gate.json','symmetry-checks.json','rim_finish.CATPart']):
            folder = self.run_file(str(i),'completed')
            (folder/filename).write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'摘要'):
                evaluate([folder])

    def test_later_attempt_does_not_make_first_time_work_a_repeat(self):
        folder = self.run_file('retry','execution_error')
        path = folder/'state.json'
        state = json.loads(path.read_bytes())
        state['attempts'].append({'width':1})
        state['executions'] = [dict(step=key, attempt=n) for n,key in
                               [(1,'origin'),(2,'origin'),(2,'rim_guides')]]
        path.write_text(json.dumps(state),encoding='utf8')
        row = evaluate([folder])['runs'][0]
        self.assertEqual((row['later_attempt_calls'],row['repeated_calls']),(2,1))
        state['attempts'][0]['width']=3
        path.write_text(json.dumps(state),encoding='utf8')
        with self.assertRaisesRegex(ValueError,'冻结'):
            evaluate([folder])

    def test_partial_rules_failures_and_stale_reports(self):
        rule = dict(id='Q04.test',deviation_mm=0.2,status='passed')
        report = dict(run_id='id',revision=2,results=[dict(id='Q04',status='partial',rule_results=[rule])])
        state = dict(run_id='id',revision=2,flow=dict(engineering_checks=['Q04']),engineering_report=report,status='completed')
        result = engineering(state)
        self.assertEqual(result['assessment'],'pending')
        self.assertEqual(result['rules'][0]['deviation_mm'],0.2)
        rule['status']='failed'
        self.assertEqual(engineering(state)['assessment'],'failed')
        state['revision']=3
        self.assertEqual(engineering(state)['assessment'],'pending')
