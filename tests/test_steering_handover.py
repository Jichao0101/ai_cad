"""移交只复制已核验资产，不改写状态，也不授予正式发布。"""
import hashlib,json,tempfile,unittest
from pathlib import Path
from ai_cad.steering_wheel import runtime,handover


class HandoverTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        definition=runtime.read(Path(__file__).parent/'fixtures/steering_baffle_flow.json')
        definition['steps']=definition['steps'][:1]
        self.folder,self.state=runtime.start(definition,{},self.root)
        # 文件复制协议测试，不冒充CATIA有效文件；真实模型另行实测。
        model=self.folder/'synthetic.CATPart';model.write_bytes(b'copy protocol fixture only')
        self.state['outputs']['model']={'file':model.name,'sha256':runtime.digest(model),'measurements':{}}
        (self.folder/'state.json').write_text(json.dumps(self.state),encoding='utf-8')
        self.target=self.root/'handover'

    def test_export_preserves_hashes_and_state_and_marks_development(self):
        before=(self.folder/'state.json').read_bytes()
        result=handover.export(self.folder,self.state['revision'],'model',self.target)
        manifest=runtime.read(result['manifest'])
        self.assertEqual(manifest['release_status'],'development_only')
        self.assertEqual(manifest['ds_status'],'not_evaluated')
        self.assertTrue(manifest['fixture_only'])
        self.assertEqual(len(manifest['basis_files']),1)
        self.assertTrue(all(runtime.digest(self.target/name)==value for name,value in manifest['files'].items()))
        self.assertEqual((self.folder/'state.json').read_bytes(),before)
        with self.assertRaises(FileExistsError):handover.export(self.folder,self.state['revision'],'model',self.target)

    def test_clearance_handover_carries_inputs_and_measurement_for_replay(self):
        for key,name in [('environment','environment.CATPart'),('gap','gap.json')]:
            path=self.folder/name;path.write_bytes(b'copy protocol fixture only')
            self.state['outputs'][key]={'file':name,'sha256':runtime.digest(path),'measurements':{}}
        self.state['flow']['steps'].append({'id':'clearance','operation':'clearance','inputs':{'first':'model','second':'environment'},'output':'gap','parameters':{}})
        self.state['flow_signature']=hashlib.sha256(json.dumps(self.state['flow'],sort_keys=True).encode()).hexdigest()
        (self.folder/'state.json').write_text(json.dumps(self.state),encoding='utf-8')
        result=handover.export(self.folder,self.state['revision'],'model',self.target)
        manifest=runtime.read(result['manifest'])
        self.assertTrue({'synthetic.CATPart','environment.CATPart','gap.json'}<=set(manifest['files']))
        self.assertTrue(all(runtime.digest(self.target/name)==value for name,value in manifest['files'].items()))

    def test_engineering_gaps_and_measurement_assets_survive_export(self):
        evidence=self.folder/'thickness.CATPart';evidence.write_bytes(b'measurement fixture only')
        record={'file':evidence.name,'sha256':runtime.digest(evidence),'measurements':{}}
        self.state['outputs']['thickness']=record
        report={'run_id':self.state['run_id'],'revision':self.state['revision'],
                'ds_status':'not_evaluated','results':[{'id':'Q06','name':'辐板厚度',
                'status':'not_implemented','reason':'区域规则未定义','next_action':'明确区域',
                'measurement_evidence':[{'file':record['file'],'sha256':record['sha256']}]}],
                'scope_gaps':[{'subject':'时钟弹簧','reason':'输入未绑定'}]}
        self.state['engineering_report']=report
        (self.folder/'state.json').write_text(json.dumps(self.state),encoding='utf-8')
        before=(self.folder/'state.json').read_bytes()
        result=handover.export(self.folder,self.state['revision'],'model',self.target)
        manifest=runtime.read(result['manifest'])
        self.assertEqual(manifest['engineering_report'],report)
        self.assertEqual(manifest['files'][evidence.name],record['sha256'])
        self.assertEqual(runtime.digest(self.target/evidence.name),record['sha256'])
        readme=(self.target/'README.md').read_text(encoding='utf-8')
        for text in ['Q06','not_implemented','区域规则未定义','明确区域','时钟弹簧']:
            self.assertIn(text,readme)
        html=(self.target/'engineering-checks.html').read_text(encoding='utf-8')
        self.assertIn('待实现',html)
        self.assertIn('未计算（检查尚未完整执行）',html)
        self.assertNotIn('#d9ead3',html)
        for suffix in ('pdf','xlsx'):
            name = 'engineering-checks.'+suffix
            self.assertEqual(runtime.digest(self.target/name),manifest['files'][name])
            self.assertIn(name,html)
        self.assertEqual(runtime.digest(self.target/'engineering-checks.html'),
                         manifest['files']['engineering-checks.html'])
        self.assertEqual((self.folder/'state.json').read_bytes(),before)

    def test_html_report_escapes_design_text(self):
        self.state['engineering_report']={'run_id':self.state['run_id'],'revision':self.state['revision'],
                'ds_status':'not_evaluated','results':[{'id':'Q01','name':'<script>alert(1)</script>',
                'status':'not_implemented','reason':'A&B < C','next_action':'等待'}]}
        (self.folder/'state.json').write_text(json.dumps(self.state),encoding='utf-8')
        handover.export(self.folder,self.state['revision'],'model',self.target)
        html=(self.target/'engineering-checks.html').read_text(encoding='utf-8')
        self.assertNotIn('<script>',html)
        self.assertIn('&lt;script&gt;',html)
        self.assertIn('A&amp;B &lt; C',html)

    def test_registered_checks_cannot_silently_lose_report(self):
        self.state['flow']['engineering_checks']=['Q01']
        self.state['flow_signature']=hashlib.sha256(json.dumps(self.state['flow'],sort_keys=True).encode()).hexdigest()
        (self.folder/'state.json').write_text(json.dumps(self.state),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'saved report'):
            handover.export(self.folder,self.state['revision'],'model',self.target)
        self.assertFalse(self.target.exists())

    def test_stale_engineering_report_and_unbound_evidence_rejected(self):
        report={'run_id':self.state['run_id'],'revision':self.state['revision']-1,
                'ds_status':'not_evaluated','results':[]}
        self.state['engineering_report']=report
        (self.folder/'state.json').write_text(json.dumps(self.state),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'run revision'):
            handover.export(self.folder,self.state['revision'],'model',self.target)
        report['revision']=self.state['revision']
        report['results']=[{'measurement_evidence':[{'file':'missing.CATPart','sha256':'unknown'}]}]
        (self.folder/'state.json').write_text(json.dumps(self.state),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'current output'):
            handover.export(self.folder,self.state['revision'],'model',self.target)
        self.assertFalse(self.target.exists())

    def test_changed_asset_and_stale_revision_rejected_before_directory_creation(self):
        with self.assertRaisesRegex(ValueError,'revision'):
            handover.export(self.folder,self.state['revision']-1,'model',self.target)
        (self.folder/'synthetic.CATPart').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'asset changed'):
            handover.export(self.folder,self.state['revision'],'model',self.target)
        self.assertFalse(self.target.exists())

    def test_unfinished_or_overlapping_destination_rejected(self):
        with self.assertRaisesRegex(ValueError,'separate'):
            handover.export(self.folder,self.state['revision'],'model',self.folder/'export')
        self.state['status']='check_failed'
        (self.folder/'state.json').write_text(json.dumps(self.state),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'completed'):
            handover.export(self.folder,self.state['revision'],'model',self.target)
        self.assertFalse(self.target.exists())


if __name__=='__main__':unittest.main()
