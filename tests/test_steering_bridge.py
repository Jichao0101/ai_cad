import copy,unittest
from ai_cad.steering_wheel import rim_bridge


class BridgeInputTests(unittest.TestCase):
    def test_rim_bridge_uses_current_profile_and_local_axes(self):
        from ai_cad.steering_wheel.reference_rim_bridges import corner_indices, _specification
        frame = [30,70,5, 0,0,-1, 1,0,0]
        for width in (13,14):
            profile = [(-4,11),(4,11),(width/2,4),(6,0),(3,0),(2,8),
                       (-2,8),(-3,0),(-6,0),(-width/2,4)]
            # Rotate the cap around the vertical sketch axis, then move it and reverse enumeration.
            points = [[300+v, 650+.6*u, 90-.8*u] for u,v in reversed(profile)]
            for bridge in _specification():
                for end in bridge['ends']:
                    self.assertNotIn('corner_hint_mm', end)
                    if end['name'].startswith('Rim9_'):
                        self.assertNotIn('closing_side',end)
                    else:
                        self.assertEqual(end['closing_side'],'high_u')
            self.assertEqual(corner_indices(profile,frame,points),dict(low_u=9,high_u=8))
            for invalid in (points[1:], points[:-1]+points[:1], points[:4]+[[300,650,90]]+points[5:]):
                with self.assertRaises(ValueError):
                    corner_indices(profile,frame,invalid)
            with self.assertRaises(ValueError):
                corner_indices(profile,[0]*9,points)

    def test_pairing_reacts_to_geometry_and_rejects_twist_or_tie(self):
        from ai_cad.steering_wheel.reference_rim_bridges import pair_corners, _specification
        for bridge in _specification():
            seed, = [end['name'] for end in bridge['ends'] if 'closing_side' in end]
            other, = [end['name'] for end in bridge['ends'] if end['name']!=seed]
            corners={seed:dict(low_u=[0,0,0],high_u=[4,0,0]),
                     other:dict(low_u=[0,0,20],high_u=[4,0,20])}
            caps={seed:dict(guide_endpoint_mm=[10,0,0]),other:dict(guide_endpoint_mm=[10,0,20])}
            self.assertEqual(pair_corners(bridge,corners,caps)['selected'][other],'high_u')
            corners[other]=dict(low_u=[4,0,20],high_u=[0,0,20])
            self.assertEqual(pair_corners(bridge,corners,caps)['selected'][other],'low_u')
            for x in (2,-5):
                caps[other]['guide_endpoint_mm']=[x,0,20]
                with self.assertRaises(ValueError):
                    pair_corners(bridge,corners,caps)

    def setUp(self):
        self.parameters={'section_kind':'rectangle','sections':[
            {'center_mm':[0,0,z],'x':[1,0,0],'y':[0,1,0],'width_mm':20,'thickness_mm':5} for z in [0,40]]}

    def test_ambiguous_orientation_rejected_before_cad(self):
        for y in ([0,-1,0],[0,0,1]):
            p=copy.deepcopy(self.parameters);p['sections'][1]['y']=y
            with self.assertRaisesRegex(ValueError,'travel direction'):rim_bridge.create(None,None,p)

    def test_tangent_option_rejects_unimplemented_section_and_non_boolean(self):
        self.parameters['tangent_ends']=True
        with self.assertRaisesRegex(ValueError,'circular'):rim_bridge.create(None,None,self.parameters)
        for value in (1,'true',None):
            self.parameters['tangent_ends']=value
            with self.assertRaisesRegex(ValueError,'boolean'):rim_bridge.create(None,None,self.parameters)

    def test_degenerate_pair_rejected_before_cad(self):
        self.parameters['sections'][1]['center_mm']=[0,0,0]
        with self.assertRaisesRegex(ValueError,'distinct'):rim_bridge.create(None,None,self.parameters)

    def test_invalid_dimension_rejected_before_cad(self):
        for value in (False,0,-1,float('nan')):
            self.parameters['sections'][1]['thickness_mm']=value
            with self.assertRaisesRegex(ValueError,'dimensions'):rim_bridge.create(None,None,self.parameters)

    def test_circular_closing_points_ignore_equivalent_plane_axis_flips(self):
        basis={'origin_mm':[0,0,0],'x':[1,0,0],'y':[0,1,0],'z':[0,0,1]}
        records={}
        for role,x,center in [('first',[.6,.8,0],[0,0,0]),('second',[-.6,.8,0],[20,0,0])]:
            spec={'center_mm':center,'x':x,'y':[0,0,1],'radius_mm':2}
            records[role]={'measurements':{'end_sections':{'coordinate_system':'design_global','section_kind':'circle',
                'sections':{'start':spec,'end':spec}}}}
        ends={'first':'end','second':'start'}
        expected=rim_bridge.from_endpoints(basis,records,ends)
        flipped=copy.deepcopy(records)
        spec=flipped['second']['measurements']['end_sections']['sections']['start']
        spec['x']=[-v for v in spec['x']];spec['y']=[-v for v in spec['y']]
        self.assertEqual(rim_bridge.from_endpoints(basis,flipped,ends),expected)
        self.assertEqual([s['x'] for s in expected['sections']],[[0,0,1],[0,0,1]])
        self.assertEqual([s['center_mm'] for s in expected['sections']],[[0,0,0],[20,0,0]])

    def test_rectangle_endpoint_orientation_is_preserved_and_mixed_kinds_rejected(self):
        basis={'origin_mm':[10,20,30],'x':[1,0,0],'y':[0,1,0],'z':[0,0,1]}
        spec={'center_mm':[10,20,50],'x':[0,-1,0],'y':[1,0,0],'width_mm':12,'thickness_mm':8.4}
        record={'measurements':{'end_sections':{'coordinate_system':'design_global','section_kind':'rectangle','sections':{'start':spec,'end':spec}}}}
        records={'first':record,'second':copy.deepcopy(record)};ends={'first':'end','second':'start'}
        result=rim_bridge.from_endpoints(basis,records,ends)
        self.assertEqual(result['section_kind'],'rectangle')
        self.assertEqual(result['sections'][0],{**spec,'center_mm':[0,0,20]})
        records['second']['measurements']['end_sections']['section_kind']='circle'
        records['second']['measurements']['end_sections']['sections']['start']['radius_mm']=2
        with self.assertRaisesRegex(ValueError,'kinds must match'):rim_bridge.from_endpoints(basis,records,ends)

    def test_endpoint_coordinates_use_basis_and_reject_missing_evidence(self):
        basis={'origin_mm':[10,20,30],'x':[0,1,0],'y':[-1,0,0],'z':[0,0,1]}
        spec={'center_mm':[10,25,40],'x':[0,1,0],'y':[-1,0,0],'radius_mm':2}
        record={'measurements':{'end_sections':{'coordinate_system':'design_global','section_kind':'circle',
                    'sections':{'start':spec,'end':spec}}}}
        records={'first':record,'second':record};ends={'first':'end','second':'start'}
        result=rim_bridge.from_endpoints(basis,records,ends)
        self.assertEqual(result['sections'][0],{'center_mm':[5,0,10],'x':[1,0,0],'y':[0,1,0],'radius_mm':2})
        with self.assertRaisesRegex(ValueError,'no supported'):
            rim_bridge.from_endpoints(basis,{'first':{'measurements':{}},'second':record},ends)


if __name__=='__main__':unittest.main()
