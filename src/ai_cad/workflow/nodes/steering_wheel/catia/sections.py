from ai_cad.operators.cad.construction import ops
class RibUpdateError(RuntimeError):
    """更新返回 E_FAIL 且该 Rib 未更新，尚不能断定是路径或截面问题。"""


def sweep(doc, body, profile, guide, name):
    part=doc.Part
    part.InWorkObject=body
    feature=ops().solid(part).AddNewRibFromRef(ops().references(part)(profile),ops().references(part)(guide))
    feature.Name=name
    feature.SetKeepAngleOption()
    feature.MoveProfileToPath=False
    try:
        part.Update()
    except Exception as error:
        info = getattr(error, 'excepinfo', None)
        if (getattr(error, 'hresult', None) == -2147352567
                and isinstance(info, tuple) and len(info) == 6 and info[5] == -2147467259):
            try:
                stale = part.IsUpToDate(feature) is False
            except Exception:
                stale = False
            if stale:
                raise RibUpdateError(f'{name} 未更新。{error}') from error
        raise
    return feature
