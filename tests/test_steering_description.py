"""模型与独立宿主读取相同参数影响关系，描述操作不访问CAD或外部资产。"""
import copy,json,subprocess,sys,tempfile,threading,unittest
from ai_cad.application import Application
from ai_cad.server import create_server
from pathlib import Path
from ai_cad.steering_wheel import flow,runtime


class DescriptionTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(__file__).resolve().parents[1]
        self.definition=runtime.read(self.root/'tests/fixtures/steering_skeleton_flow.json')

    def test_transitive_branch_effects_match_executor(self):
        before=copy.deepcopy(self.definition)
        result=flow.describe(self.definition)
        effect=result['parameter_effects']['section_radius_mm']
        self.assertEqual(effect['direct_steps'],['rim'])
        self.assertEqual(effect['affected_steps'],['rim','rim_mirror','union'])
        self.assertIn('baffle',effect['unaffected_steps'])
        self.assertEqual(self.definition,before)
        result['parameters']['section_radius_mm']['max']=999
        self.assertEqual(self.definition,before)

    def test_nested_binding_paths_and_external_manifest_omission(self):
        definition=runtime.read(self.root/'tests/fixtures/steering_baffle_flow.json')
        definition['external_objects']={'cas':{'path':'NOT_FOR_MODEL.CATPart','sha256':'private_input_hash'}}
        definition['steps'][1]['parameters']['nested']={'a/b~c':[{'parameter':'thickness_mm'}]}
        result=flow.describe(definition)
        paths=result['steps'][1]['parameter_bindings']['thickness_mm']
        self.assertIn('/thickness_mm',paths)
        self.assertIn('/nested/a~1b~0c/0',paths)
        self.assertNotIn('NOT_FOR_MODEL',json.dumps(result))
        self.assertNotIn('private_input_hash',json.dumps(result))
        self.assertNotIn('outline',result['steps'][1])

    def test_service_cli_describes_without_cad_run_or_external_asset(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            definition=copy.deepcopy(self.definition)
            definition['external_objects']={'cas':{'path':'missing.CATPart'}}
            def forbidden_connection(binding):
                self.fail('Description must not acquire CAD')
            app=Application(root/'service',{'fixture':definition},connector_factory=forbidden_connection)
            initial_entries=set((root/'service').rglob('*'))
            server=create_server(app,'x'*32)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                connection=root/'connection.json'
                connection.write_text(json.dumps({'url':'http://127.0.0.1:'+str(server.server_port),'token':'x'*32}),encoding='utf-8')
                result=subprocess.run([sys.executable,'-X','utf8',str(self.root/'clients/cli.py'),
                    '--connection',str(connection),'capabilities'],capture_output=True,text=True,encoding='utf-8',timeout=10)
                self.assertEqual(result.returncode,0,result.stderr)
                self.assertEqual(json.loads(result.stdout),{'fixture':{
                    **flow.describe(definition), 'required_inputs':['cas']}})
                self.assertEqual(set((root/'service').rglob('*')),initial_entries)
                self.assertNotIn('missing.CATPart',result.stdout)
            finally:
                server.shutdown();thread.join(timeout=5);server.server_close();app.close()


if __name__=='__main__':unittest.main()
