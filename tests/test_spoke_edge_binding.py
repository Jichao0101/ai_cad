"""边身份必须唯一；无法确认时在创建切除草图前停止。"""
import copy
import unittest
from unittest.mock import MagicMock, patch
from ai_cad.steering_wheel import reference_spoke


class EdgeBindingTests(unittest.TestCase):
    def setUp(self):
        self.doc = MagicMock()
        self.edges = [MagicMock(DisplayName='edge-a'), MagicMock(DisplayName='edge-b')]
        self.samples = [[0,0,0,1,0,0,2,0,0], [0,3,0,1,3,0,2,3,0]]
        self.spec = {'surface_path': [{'collection':'HybridBodies','name':'input'}],
                     'source_edge_bindings': [{'samples_mm':s,'length_mm':2} for s in self.samples]}

    def run_binding(self, duplicate=False):
        edges = self.edges + ([self.edges[0]] if duplicate else [])
        selection = self.doc.Selection
        selection.Count2 = len(edges)
        selection.Item2.side_effect = lambda i: MagicMock(Reference=edges[i-1])
        measured = [MagicMock(Length=2), MagicMock(Length=2)]
        self.doc.GetWorkbench.return_value.GetMeasurable.side_effect = lambda ref: measured[self.edges.index(ref)]
        with patch.object(reference_spoke, 'resolve_object'), patch.object(reference_spoke, '_values',
                side_effect=lambda obj,*args:self.samples[measured.index(obj)]), patch.object(
                reference_spoke, '_create_positioned_sketch', side_effect=RuntimeError('binding accepted')) as create:
            try:
                reference_spoke.create_middle_cut(self.doc,self.spec)
            finally:
                self.created = create.call_count

    def test_duplicate_edge_identity_stops_before_sketch(self):
        with self.assertRaisesRegex(ValueError,'ambiguous'):
            self.run_binding(duplicate=True)
        self.assertEqual(self.created,0)

    def test_changed_geometry_stops_before_sketch(self):
        self.spec=copy.deepcopy(self.spec)
        self.spec['source_edge_bindings'][0]['samples_mm'][3]=1.1
        with self.assertRaisesRegex(ValueError,'missing'):
            self.run_binding()
        self.assertEqual(self.created,0)

    def test_reversed_edge_direction_preserves_identity(self):
        self.spec=copy.deepcopy(self.spec)
        self.spec['source_edge_bindings'][0]['samples_mm']=[2,0,0,1,0,0,0,0,0]
        with self.assertRaisesRegex(RuntimeError,'binding accepted'):
            self.run_binding()
        self.assertEqual(self.created,1)

    def test_legacy_face_ids_are_not_a_fallback(self):
        self.spec['source_face_pairs']=[[1,2],[3,4]]
        with self.assertRaisesRegex(ValueError,'legacy'):
            self.run_binding()
        self.assertEqual(self.created,0)
