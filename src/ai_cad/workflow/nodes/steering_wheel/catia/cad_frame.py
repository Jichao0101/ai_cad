"""CATIA草图轴系数组封送；整数VARIANT可能被客户端静默忽略。"""
from ai_cad.operators.cad.construction import ops


def read(sketch):

    value = ops().coordinates(sketch, 'GetAbsoluteAxisData', 9)
    return list(value)


def set_verified(sketch, frame):
    expected=[float(v) for v in frame]
    sketch.SetAbsoluteAxisData(tuple(expected))
    actual=read(sketch)
    if any(abs(a-b)>1e-7 for a,b in zip(expected,actual)):
        raise ValueError(f'Sketch frame mismatch: expected {expected}, measured {actual}')
