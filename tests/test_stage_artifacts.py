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

    def test_exported_documents_use_one_revision_and_keep_missing_values_blank(self):
        from openpyxl import load_workbook
        from pypdf import PdfReader
        from ai_cad.steering_wheel import checks
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            step = dict(id='solid',operation='reference_baffle_solid',output='part',inputs={},parameters={})
            state = dict(flow=dict(steps=[step],parameters={},engineering_checks=['Q04','Q06']),
                         status='check_failed',run_id='fixture',revision=12,completed=[],events=[],outputs={})
            measured = dict(status='measured',technical_consistency=True,cap_separation_mm=9)
            state['outputs']['part'] = dict(file='mock',sha256='fixture',measurements={'q06_measurement':measured})
            report = state['engineering_report'] = checks.engineering_report(state)
            report['results'][0]['name'] = '=1+1'
            write_index(root,state)
            directory = root/'stages/stage-01'
            downloads = json.loads((directory/'index.json').read_text(encoding='utf8'))['engineering_downloads']
            html = (root/'engineering-checks.html').read_text(encoding='utf8')
            self.assertEqual(set(downloads),{'xlsx','pdf','json'})
            for ext, item in downloads.items():
                path = directory/item['file']
                self.assertIn(path.name, html)
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),item['sha256'])
            pdf = PdfReader(str(root/'engineering-checks-r12.pdf'))
            text = ''.join(page.extract_text() for page in pdf.pages)
            for value in ('工程检查报告','fixture','revision 12','未通过','未执行','8.4','9 mm'):
                self.assertIn(value, text)
            book = load_workbook(root/'engineering-checks-r12.xlsx')
            self.assertEqual(book['检查明细']['B2'].data_type,'s')
            self.assertEqual(book['检查明细']['B2'].value,'=1+1')
            sheet = book['子规则数值']
            self.assertIsNone(sheet['E2'].value)
            self.assertEqual(sheet['D7'].value,8.4)
            self.assertEqual(sheet['E7'].value,9)
            self.assertAlmostEqual(sheet['F7'].value,.6)
            book.close()
            snapshot = root/'engineering-checks-r12.json'
            self.assertEqual(json.loads(snapshot.read_text(encoding='utf8')),report)
            state.update(revision=13,outputs={})
            state['engineering_report'] = checks.engineering_report(state)
            write_index(root,state)
            self.assertNotIn('r12.xlsx',(root/'engineering-checks.html').read_text(encoding='utf8'))
            self.assertEqual(json.loads(snapshot.read_text(encoding='utf8')),report)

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
