"""模型客户端显式资源配置，不调用模型或CAD。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from clients import model_cli


class ModelClientPathTests(unittest.TestCase):
    def test_explicit_files_without_repository_root(self):
        with tempfile.TemporaryDirectory(prefix='模型 配置 ') as temporary:
            root=Path(temporary)
            (root/'skill.md').write_text('独立Skill',encoding='utf-8')
            (root/'model.env').write_text('AI_CAD_MODEL_NAME=file-model',encoding='utf-8')
            for name in ['connection','binding']:
                (root/(name+'.json')).write_text('{}',encoding='utf-8')
            arguments=['model-client','设计要求','--connection',str(root/'connection.json'),
                        '--binding',str(root/'binding.json'),'--workflow','sample',
                        '--session',str(root/'output/session.json'),'--skill',str(root/'skill.md'),
                        '--env-file',str(root/'model.env')]
            def session(connection,workflow,binding,requirement,skill,path,propose,**options):
                self.assertEqual(skill,'独立Skill')
                self.assertEqual(path,root/'output/session.json')
                propose({},None)
                return {'state':{'status':'completed'}}
            with patch('sys.argv',arguments), patch.dict(os.environ,{'AI_CAD_MODEL_NAME':'process-model'},clear=True), patch.object(model_cli,'run_session',side_effect=session), patch.object(model_cli.model_adapter,'propose') as proposal, patch('builtins.print'):
                self.assertEqual(model_cli.main(),0)
                self.assertEqual(proposal.call_args.kwargs['model'],'process-model')


if __name__=='__main__':
    unittest.main()
