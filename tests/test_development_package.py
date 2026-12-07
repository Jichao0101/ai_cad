"""验证开发包包含真实流程运行资源；不生成包或声称部署验收。"""
import importlib.util
from pathlib import Path
import unittest


class PackageTests(unittest.TestCase):
    def test_registered_workflow_runtime_resources_are_included(self):
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location('package_builder', root/'tools/build_steering_package.py')
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        selected = {p.resolve().relative_to(root).as_posix() for p in builder.package_files(root)}
        for name in ('section9_profile.json', 'section_pair_profiles.json',
                     'section_sources.json', 'reference_rim_bridges.json'):
            self.assertIn('src/ai_cad/steering_wheel/'+name, selected)
        self.assertFalse(any(p.startswith(('runs/', 'archive/', 'examples/')) for p in selected))
        self.assertFalse(any('reference_armature_flow.json' in p or
                             'reference_baffle_flow.json' in p or
                             'reference_spoke_flow.json' in p for p in selected))


if __name__ == '__main__':
    unittest.main()
