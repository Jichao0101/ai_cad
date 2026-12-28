"""F14 原生截线的椭圆中心。仅在 06 的重开工作副本上建立采样点。"""
from ai_cad.operators.cad.construction import ops
import math

from .datum import dot

TOL = 1e-5  # mm，沿用边端点读回精度，不允许按业务公差拟合


def _quadratic(samples):
    # 以负 X 极值为原点，切线平行 Z，圆锥方程为 aX²+2bXZ+cZ²=X。
    # 取三个独立方程消元，其余点独立验证，不做最小二乘拟合。
    rows = [[u*u,2*u*v,v*v,u] for u,v in samples]
    for k in range(3):
        i = max(range(k,len(rows)),key=lambda j:abs(rows[j][k]))
        pivot = rows[i][k]
        if abs(pivot)<1e-10:
            return None
        rows[i],rows[k] = rows[k],rows[i]
        rows[k] = [x/pivot for x in rows[k]]
        for j,row in enumerate(rows):
            if j!=k:
                rows[j] = [x-row[k]*y for x,y in zip(row,rows[k])]
    return [row[3] for row in rows[:3]]


def recognize(points, extreme):
    """按弧序验证正定性、整圈覆盖与每一点到理论轮廓的径向误差。"""
    if (len(points)<12 or math.dist(points[0],points[-1])>TOL
            or not all(math.isfinite(t) for p in [*points,extreme] for t in p)):
        return None
    u0,v0 = extreme
    local = [(u-u0,v-v0) for u,v in points]
    coeff = _quadratic(local)
    if coeff is None:
        return None
    a,b,c = coeff
    det = a*c-b*b
    if a<=0 or det<=0:
        return None
    h,k = c/(2*det),-b/(2*det)
    if not u0 < u0+h < 0:
        return None
    angles = []
    errors = []
    for u,v in local:
        x,y = u-h,v-k
        q = a*x*x+2*b*x*y+c*y*y
        if not q>0:
            return None
        error = math.hypot(x,y)*abs(1-math.sqrt(h/(2*q)))
        if not error<=TOL:
            return None
        errors.append(error)
        angles.append(math.atan2(y,x))
    turns = [math.remainder(y-x,math.tau) for x,y in zip(angles,angles[1:])]
    if not (all(t>0 for t in turns) or all(t<0 for t in turns)):
        return None
    if abs(abs(math.fsum(turns))-math.tau)>1e-6:
        return None
    return dict(center_uv_mm=[u0+h,v0+k],sample_count=len(points)-1,
                max_radial_error_mm=max(errors),coefficients=coeff)


def _loops(edges):
    """仅遍历负 X 侧不分叉的闭环，保留每条边相对环的朝向。"""
    left=set(range(len(edges)))
    while left:
        first=left.pop()
        ref,start,end=edges[first]
        loop=[(ref,False)]
        while math.dist(start,end)>TOL:
            choices=[(i,j) for i in left for j in (1,2) if math.dist(end,edges[i][j])<=TOL]
            if len(choices)!=1:
                break
            i,j=choices[0]
            left.remove(i)
            loop.append((edges[i][0],j==2))
            end=edges[i][3-j]
        else:
            yield loop


def observe_ellipse(doc,curve,body,origin,x,z,extreme):
    from .rim_guides import _topology, _values, _editable_edge_name
    part = doc.Part
    spa = ops().metrology(doc)
    def uv(point):
        delta = [a-b for a,b in zip(point,origin)]
        return [dot(delta,x),dot(delta,z)]
    edges=[]
    for ref in _topology(doc,curve,'CGMEdge'):
        pts=_values(spa.GetMeasurable(ref),'GetPointsOnCurve',9)
        ends=uv(pts[:3]),uv(pts[-3:])
        if max(p[0] for p in ends)<0:
            edges.append((ref,*ends))
    matches=[]
    for loop in _loops(edges):
        # 拆边截线先用已有端点和中点排除非椭圆，减少临时特征。
        coarse=[]
        for ref,reverse in loop:
            pts=_values(spa.GetMeasurable(ref),'GetPointsOnCurve',9)
            coarse.extend((uv(pts[-3:] if reverse else pts[:3]),uv(pts[3:6])))
        if len(coarse)>=12 and not recognize(coarse+[coarse[0]],extreme):
            continue
        samples=[]
        for ref,reverse in loop:
            pts=_values(spa.GetMeasurable(ref),'GetPointsOnCurve',9)
            support=part.CreateReferenceFromBRepName(_editable_edge_name(ref.DisplayName),curve)
            factory=ops().wireframe(part)
            if len(loop)==1:
                anchor=factory.AddNewPointCoord(*pts[:3])
                body.AppendHybridShape(anchor)
                part.UpdateObject(anchor)
                feature=factory.AddNewPointOnCurveWithReferenceFromPercent(
                    support,ops().references(part)(anchor),.5,False)
            else:
                feature=factory.AddNewPointOnCurveFromPercent(support,.5,False)
            body.AppendHybridShape(feature)
            feature_ref=ops().references(part)(feature)
            # SPA 端点顺序不一定与百分比参数的方向相同。
            segment=[uv(pts[:3])]
            for i in range(1,16):
                feature.Ratio.Value=i/16
                part.UpdateObject(feature)
                if not part.IsUpToDate(feature):
                    raise ValueError('12 点截线采样未更新')
                segment.append(uv(_values(spa.GetMeasurable(feature_ref),'GetPoint',3)))
            segment.append(uv(pts[-3:]))
            if math.dist(segment[0],segment[1])>math.dist(segment[0],segment[-2]):
                segment[1:-1]=reversed(segment[1:-1])
            if reverse:
                segment.reverse()
            samples.extend(segment[:-1])
        result=recognize(samples+[samples[0]],extreme)
        if result:
            matches.append(result)
    return matches[0] if len(matches)==1 else None
