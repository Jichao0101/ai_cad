"""Engineering role bindings and design intent independent of the CAD platform."""

from ai_cad.operators.geometry.symmetry import solve, delta

ROLES = {**{f"左侧特征点{i}":"point" for i in range(1,5)},
         "A面":"surface", "管柱轴线":"curve", "开关包络":"surface"}
PARAMETERS = {
    "baffle_width_mm":"辐板宽度", "reference_offset_mm":"参考偏置",
    "guide_extension_mm":"引导线延伸", "section9_offset_mm":"9点偏置",
    "section9_width_mm":"9点宽度", "section12_width_mm":"12点宽度",
    "section6_width_mm":"6点宽度", "draft_second_angle_deg":"第二侧拔模角",
    "first_spline_start_tension":"首条样条起点张力", "baffle_thickness_mm":"辐板厚度",
    "section12_leather_mm":"12点皮革厚度", "section12_mat_mm":"12点加热垫厚度",
    "section12_foam_mm":"12点发泡厚度",
}


def suggest(rows):
    """Names are hints only. Do not assign the entire design to one file by accident."""
    proposals = {}
    for role in ROLES:
        ids = [i for i,row in enumerate(rows)
               if row["path"][-1]["name"].strip().casefold()==role.casefold()]
        if len(ids)==1:
            proposals[role] = ids[0]
    if len({r["source"] for r in rows})>1 and len({rows[i]["source"] for i in proposals.values()})==1:
        return {}
    return proposals


def bind(rows, chosen, sources):
    if not isinstance(chosen,dict) or set(chosen)!=set(ROLES):
        raise ValueError("请为七个设计角色分别选择对象。")
    if any(type(i) is not int or not 0<=i<len(rows) for i in chosen.values()):
        raise ValueError("选区已失效。")
    if len(set(chosen.values()))!=len(chosen):
        raise ValueError("不同角色不能引用同一对象。")
    resolved = {role:rows[i] for role,i in chosen.items()}
    if {o["source"] for o in resolved.values()}!=set(sources):
        raise ValueError("存在未使用的文件，请核对 A 面和开关包络来源。")
    return resolved


def verify_geometry(measures):
    for role,family in ROLES.items():
        if measures[role]["family"]!=family:
            raise ValueError(f"{role} 的几何类型不匹配，请重新选择。")
    points = [measures[f"左侧特征点{i}"]["positions_mm"] for i in (1,3,2,4)]
    a = measures["管柱轴线"]["positions_mm"]
    return solve(points, a[:3], delta(a[-3:],a[:3]), [0,1,0])
