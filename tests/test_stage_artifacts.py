import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from ai_cad.stage_artifacts import write_index


class StageArtifactTests(unittest.TestCase):
    def test_engineering_html_refreshes_at_failed_and_waiting_revisions(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            report={'run_id':'fixture','revision':2,'ds_status':'not_evaluated','results':[]}
            state={'flow':{'steps':[{'id':'step','operation':'datum','inputs':{},'output':'part','parameters':{}}],'parameters':{}},'run_id':'fixture','revision':2,'status':'check_failed',
                   'completed':[],'events':[],'outputs':{},'engineering_report':report}
            write_index(root,state)
            self.assertIn('revision：2',(root/'engineering-checks.html').read_text(encoding='utf-8'))
            state.update(revision=3,status='waiting_confirmation')
            with self.assertRaisesRegex(ValueError,'revision'):write_index(root,state)
            report['revision']=3
            write_index(root,state)
            self.assertIn('revision：3',(root/'engineering-checks.html').read_text(encoding='utf-8'))
            self.assertFalse((root/'engineering-checks.html.tmp').exists())

    def test_stage_gate_groups_and_invalidated_outputs_refresh_without_copying_parts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            steps=[{'id':name,'operation':'datum','inputs':{},'output':name,'parameters':{},'requires_confirmation':True}
                   for name in ('first','second')]
            part=root/'generated.CATPart';part.write_bytes(b'fixture not real CAD')
            report=root/'confirmation.json';report.write_text('{}')
            state={'flow':{'steps':steps,'parameters':{},'max_attempts':3},'run_id':'fixture','revision':2,
                   'status':'waiting_confirmation','completed':['first'],'events':[],
                   'outputs':{'first':{'file':part.name,'sha256':hashlib.sha256(part.read_bytes()).hexdigest()}},
                   'pending_confirmation':{'step':'first','report':report.name,'fingerprint':hashlib.sha256(report.read_bytes()).hexdigest()}}
            original=copy.deepcopy(state)
            write_index(root,state)
            first=json.loads((root/'stages/stage-01/index.json').read_text(encoding='utf-8'))
            self.assertEqual({x['kind'] for x in first['artifacts']},{'output','confirmation'})
            self.assertEqual(first['artifacts'][0]['file'],'../../generated.CATPart')
            self.assertEqual(json.loads((root/'stages/stage-02/index.json').read_text())['artifacts'],[])
            self.assertEqual(state,original)
            self.assertEqual(len(list(root.rglob('*.CATPart'))),1)
            state.update(revision=3,completed=[],outputs={},status='running');state.pop('pending_confirmation')
            write_index(root,state)
            self.assertEqual(json.loads((root/'stages/stage-01/index.json').read_text())['artifacts'],[])


if __name__=='__main__':unittest.main()
