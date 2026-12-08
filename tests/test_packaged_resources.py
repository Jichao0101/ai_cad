"""从独立ZIP包读取固定资源；不是PyInstaller或真实CAD验收。"""
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


class PackagedResourcesTests(unittest.TestCase):
    def test_resources_without_source_tree_or_original_module_filename(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix='AI CAD 资源 ') as temporary:
            bundle = Path(temporary) / 'application.zip'
            with zipfile.ZipFile(bundle, 'w') as archive:
                for source in (root/'src/ai_cad').rglob('*'):
                    if source.suffix in {'.py', '.json'}:
                        archive.write(source, source.relative_to(root/'src'))
            code = """
import sys,json
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
from ai_cad.steering_wheel import section_profile,section_pair_profiles,section_sources,reference_rim_bridges
assert '.zip' in section_profile.__file__
for module in (section_profile,section_pair_profiles,section_sources,reference_rim_bridges):
 module.__file__='missing/source.py'
assert section_pair_profiles._specification('6')
assert reference_rim_bridges._specification()
with patch.object(section_profile,'create',side_effect=lambda doc,path,spec,width:spec):
 assert section_profile.build(None,{'surface_path':[],'width_mm':13})['constraints']
assert json.loads(section_sources.files(section_sources.__package__).joinpath('section_sources.json').read_text(encoding='utf-8'))['curves']
"""
            result = subprocess.run([sys.executable, '-I', '-c', code, str(bundle)],
                                    cwd=temporary,capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':
    unittest.main()
