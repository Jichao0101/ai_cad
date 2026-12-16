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
                reference_spoke.create_middle_boundary(self.doc,self.spec)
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


class ProjectedAnchorTests(unittest.TestCase):
    def setUp(self):
        self.sketch = MagicMock()
        self.points = [MagicMock(), MagicMock()]
        for point in self.points:
            point._oleobj_.GetTypeInfo.return_value.GetDocumentation.return_value = ('Point2D',)
        self.sketch.GeometricElements.Count = 2
        self.sketch.GeometricElements.Item.side_effect = lambda i: self.points[i-1]
        self.spec = {
            'source_edge_bindings': [
                {'samples_mm': [10,22,33, 10,23,33, 10,24,33]},
                {'samples_mm': [10,25,36, 10,25,35, 10,25,34]}],
            'anchor_endpoints': [{'edge':0,'endpoint':0}, {'edge':1,'endpoint':1}]}

    def anchors(self, coordinates=None):
        coordinates = coordinates if coordinates is not None else [[2,3],[5,4]]
        with patch.object(reference_spoke.cad_frame, 'read', return_value=[10,20,30,0,1,0,0,0,1]), \
                patch.object(reference_spoke, '_values', side_effect=lambda obj,*args: coordinates[self.points.index(obj)]):
            return reference_spoke._projected_edge_anchors(self.sketch, self.spec)

    def test_translated_rotated_frame_returns_native_associative_points(self):
        self.assertEqual(self.anchors(), self.points)

    def test_changed_selected_endpoint_uses_current_geometry(self):
        self.spec['source_edge_bindings'][0]['samples_mm'][1] = 23
        self.assertEqual(self.anchors([[3,3],[5,4]]), self.points)

    def test_missing_or_duplicate_projected_point_is_rejected(self):
        for coordinates in ([[9,9],[5,4]], [[2,3],[2,3]]):
            with self.assertRaisesRegex(ValueError, 'missing or ambiguous'):
                self.anchors(coordinates)

    def test_midpoint_and_duplicate_endpoint_selection_are_rejected(self):
        self.spec['anchor_endpoints'][0]['endpoint'] = 2
        with self.assertRaisesRegex(ValueError, 'endpoint selections'):
            self.anchors()
        self.spec['anchor_endpoints'] = [{'edge':0,'endpoint':0}]*2
        with self.assertRaisesRegex(ValueError, 'endpoint selections'):
            self.anchors()

    def test_frozen_uv_coordinates_are_not_a_fallback(self):
        self.spec['anchor_uv_mm'] = [[2,3],[5,4]]
        with self.assertRaisesRegex(ValueError, 'Frozen'):
            self.anchors()
