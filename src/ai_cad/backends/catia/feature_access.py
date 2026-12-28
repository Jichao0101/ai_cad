"""V5 construction factories, object interfaces and COM array marshalling."""
from ai_cad.operators.cad.construction import Construction


class FeatureAccess(Construction):
    def groups(self, owner):
        return owner.HybridBodies

    def wireframe(self, part):
        return part.HybridShapeFactory

    def solid(self, part):
        return part.ShapeFactory

    def references(self, part):
        return part.CreateReferenceFromObject

    def metrology(self, document):
        return document.GetWorkbench("SPAWorkbench")

    def coordinates(self, target, method, count, reference=None):
        import pythoncom
        import win32com.client
        values = win32com.client.VARIANT(
            pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [0.] * count)
        extra = () if reference is None else (reference._oleobj_,)
        obj = target._oleobj_
        obj.Invoke(obj.GetIDsOfNames(method), 0, 1, 0, *extra, values)
        return list(values.value)

    def direction_vector(self, direction):
        obj = direction._oleobj_
        return [obj.Invoke(obj.GetIDsOfNames("Get"+axis+"Val"), 0, 1, 1) for axis in "XYZ"]

    def kind(self, feature):
        return feature._oleobj_.GetTypeInfo().GetDocumentation(-1)[0]

    def loft(self, feature):
        import pythoncom
        import pywintypes
        import win32com.client
        interface = pywintypes.IID("{8cd8dac4-103d-0000-0280-020e60000000}")
        return win32com.client.Dispatch(feature._oleobj_.QueryInterface(interface, pythoncom.IID_IDispatch))

    def loft_section(self, loft, rank):
        import pythoncom
        from win32com.client import Dispatch, VARIANT
        curve = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_DISPATCH, None)
        orientation = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        closing = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_DISPATCH, None)
        obj = loft._oleobj_
        obj.Invoke(obj.GetIDsOfNames("GetSectionFromLoft"), 0, 1, 0, rank, curve, orientation, closing)
        return Dispatch(curve.value), orientation.value, Dispatch(closing.value) if closing.value else None
