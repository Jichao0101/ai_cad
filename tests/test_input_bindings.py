import copy
import hashlib
import tempfile
import unittest
from pathlib import Path
from ai_cad.input_bindings import snapshot, verify


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.sources = {}
        for key in ('appearance', 'column'):
            path = Path(self.temp.name)/(key+'.CATPart'); path.write_bytes(('customer '+key).encode())
            self.sources[key] = {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                                 'unit': 'mm', 'coordinate_system': 'design_global'}
        self.roles = {'A面': 'surface', '管柱轴线': 'curve'}
        self.bindings = {role: {'source': source, 'object_path': [{'collection': 'HybridShapes', 'name': role}]}
                         for role, source in zip(self.roles, self.sources)}

    def test_customer_multifile_snapshot_is_independent_of_registered_sample(self):
        frozen = snapshot(self.sources, self.bindings, self.roles)
        verify(frozen)
        self.bindings['A面']['object_path'][0]['name'] = 'changed'
        self.assertEqual(frozen['bindings']['A面']['object_path'][0]['name'], 'A面')
        self.assertEqual(frozen['required_roles'], self.roles)

    def test_shared_source_can_supply_multiple_roles(self):
        del self.sources['column']; self.bindings['管柱轴线']['source'] = 'appearance'
        self.assertEqual(len(snapshot(self.sources, self.bindings, self.roles)['sources']), 1)

    def test_changed_file_cannot_refresh_frozen_version(self):
        frozen = snapshot(self.sources, self.bindings, self.roles)
        old = copy.deepcopy(frozen)
        Path(self.sources['appearance']['path']).write_bytes(b'changed geometry')
        with self.assertRaisesRegex(ValueError, 'version changed'): verify(frozen)
        self.assertEqual(frozen, old)

    def test_missing_unknown_or_malformed_role_rejected(self):
        for bad in ({}, {**self.bindings, 'extra': self.bindings['A面']},
                    {**self.bindings, 'A面': {'source': 'unknown', 'object_path': []}},
                    {**self.bindings, 'A面': {'source': 'appearance', 'object_path': [{'collection': '__dict__', 'name': 'A'}]}}):
            with self.subTest(binding=bad), self.assertRaises(ValueError): snapshot(self.sources, bad, self.roles)

    def test_duplicate_source_paths_relative_path_and_local_coordinates_rejected(self):
        for field, value in [('path', self.sources['appearance']['path']), ('path', 'relative.CATPart'),
                             ('coordinate_system', 'part_local'), ('unit', 'm'), ('sha256', 'new')]:
            sources = copy.deepcopy(self.sources); sources['column'][field] = value
            with self.subTest(field=field,value=value), self.assertRaises(ValueError): snapshot(sources, self.bindings, self.roles)

    def test_unused_source_rejected(self):
        self.sources['unused'] = self.sources['appearance']
        with self.assertRaisesRegex(ValueError, 'explicit role'): snapshot(self.sources, self.bindings, self.roles)


if __name__ == '__main__': unittest.main()
