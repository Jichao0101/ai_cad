import unittest
from projects.steering_wheel.surface_spoke import create

class SurfaceSpokeInputTests(unittest.TestCase):
    def test_missing_boundary_definition_has_no_cad_fallback(self):
        for params in [{}, {'join_tolerance_mm':.001}, {'connections':{},'join_tolerance_mm':.001},
                       {'connections':{'6':[]},'join_tolerance_mm':.001}]:
            with self.subTest(params=params), self.assertRaises(ValueError):create(None,params)

    def test_join_tolerance_must_be_explicit_and_positive(self):
        for tolerance in [None,False,0,-1,float('nan'),float('inf')]:
            with self.subTest(tolerance=tolerance), self.assertRaises(ValueError):
                create(None,{'connections':{'4':[]},'join_tolerance_mm':tolerance})

if __name__=='__main__':unittest.main()
