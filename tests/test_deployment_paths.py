"""业务文件迁移只改变位置，不改输入身份或规则。"""
import json
import tempfile
import unittest
from pathlib import Path
from ai_cad.server import load_workflows


class DeploymentPathsTests(unittest.TestCase):
    def test_relocated_input_keeps_identity_rules_and_original_file(self):
        with tempfile.TemporaryDirectory(prefix='部署 路径 ') as temporary:
            root=Path(temporary);flow=root/'flow.json';config=root/'config.json'
            original={'external_objects':{'surface':{'path':'D:/old/input.CATPart','sha256':'a'*64,
                         'objects':{'A':[{'collection':'HybridShapes','name':'A'}]}}},'steps':[{'check':'fixed'}]}
            flow.write_text(json.dumps(original),encoding='utf-8')
            config.write_text(json.dumps({'workflows':{'sample':'flow.json'},
                'input_paths':{'sample':{'surface':'inputs/中文 Part.CATPart'}}}),encoding='utf-8')
            loaded=load_workflows(config)['sample']
            expected=json.loads(json.dumps(original))
            expected['external_objects']['surface']['path']=str((root/'inputs/中文 Part.CATPart').resolve())
            self.assertEqual(loaded,expected)
            self.assertEqual(json.loads(flow.read_text()),original)
            # 文件存在性/哈希由既有输入加载器判断，不在此阶段调用CAD。
            for mapping in ({'unknown':{}},{'sample':{'unknown':'x'}},{'sample':{'surface':{'sha256':'override'}}}):
                config.write_text(json.dumps({'workflows':{'sample':'flow.json'},'input_paths':mapping}))
                with self.assertRaises(ValueError):load_workflows(config)
            config.write_text(json.dumps({'workflows':{'sample':'flow.json'}}))
            self.assertEqual(load_workflows(config)['sample'],original)


if __name__=='__main__':unittest.main()
