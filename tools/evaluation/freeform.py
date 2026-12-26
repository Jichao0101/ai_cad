"""Synthetic evaluation only. Reference sections and fixture transforms never enter model payloads."""
from math import dist
from pathlib import Path
import stat
from uuid import uuid4

from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.geometry import _vector


def generate(pid, exe, root, case):
    # Coordinates are fixture data, not construction settings.
    if case not in ("parallel", "warp", "crown"):
        raise ValueError("Unknown fixture")
    root.mkdir()
    path = root / (uuid4().hex+".CATPart")
    app = connect(pid, exe)
    doc = app.Documents.Add("Part")
    part = doc.Part
    body = part.HybridBodies.Add()
    body.Name = "Geometry"
    factory = part.HybridShapeFactory
    ref = part.CreateReferenceFromObject
    spa = doc.GetWorkbench("SPAWorkbench")

    def add(obj, name):
        body.AppendHybridShape(obj)
        obj.Name = name
        part.UpdateObject(obj)
        return obj

    seam = {}
    roles = ("S1", "S2", "S3")
    for role, (x, y, offset, sign) in zip(roles, (
            [(0, 18, False, 1), (66, 7, False, 1), (0, 0, False, -1)] if case == "parallel" else
            [(67, -5, False, -1), (0, 0, False, -1), (0, 24, True, 1)])):
        def section(name, side, rise):
            spline = factory.AddNewSpline()
            for index, (u, v, h, change) in enumerate([
                    (0, 0, 0, 1), (10, 2, 5, -2), (25, -1, 3, 5), (38, 1, -3, 3), (48, 0, 0, -1)]):
                xyz = float(x+u), float(y+v+sign*side), float(h + (change if offset else 0) + rise)
                p = add(factory.AddNewPointCoord(*xyz), name+"_P"+str(index))
                spline.AddPoint(ref(p))
            spline.SetClosing(0)
            return add(spline, name+"_guide")
        spline = section(role, 0., 0.)
        if x == 0:
            seam[role] = _vector(spa.GetMeasurable(ref(spline)), "GetPointsOnCurve", 9)
        if case == "crown":
            loft = factory.AddNewLoft()
            for rail in (spline, section(role+"_mid", 2.5, .45), section(role+"_outer", 5., 0.)):
                loft.AddSectionToLoft(ref(rail), 1, None)
            add(loft, role)
        else:
            direction = factory.AddNewDirectionByCoord(0., float(sign), 0.)
            add(factory.AddNewExtrude(ref(spline), 5., 0., direction), role)
    part.Update()
    if path.exists() or app.ActiveDocument.Name != doc.Name:
        raise RuntimeError("Fixture context changed")
    doc.SaveAs(str(path))
    if not doc.Saved or path != Path(doc.FullName):
        raise RuntimeError("Missing fixture")
    doc.Close()
    path.chmod(stat.S_IREAD)
    return path, roles, dict(seam=seam)


RULE = ("沿整条起伏长边补齐两段曲面之间的缺面，两道接缝在长边走向上须覆盖同一段，从间隔内侧接续，不得连接首尾错开的长边。另有一个干扰面。"
        "保留原有面，不覆盖已有材料，两道接缝需分别贴合原曲边全长。检查两端与中间的对应位置。"
        "有多个可行构造时优先采用能保持截面形状的简单构造。")
GOAL = ("查阅 patch 并根据匿名曲面目录自行选取要调查的面。取得精确最近点与曲率证据，"
        "比较候选接缝的位置、走势和形状，再选择对象、参数引用和构造方法。已测量的同一对面不得重复请求。"
        "允许使用任何符合条件的已登记方法，失败时重新评估。")


def verify_inputs(args, history, version):
    used = set()
    for name, val in args.items():
        if name != "input_version":
            used.update(val if isinstance(val, list) else [val])
    for o in history:
        result = o["result"]
        if (o["tool"] == "cad.precision" and result.get("version_scope") == version
                and result.get("step_derivatives") and used <= set(result["edges"]) | set(result["points"])):
            return
    raise ValueError("引用对象尚未在同一对支撑面中核实局部微分量与最近点")


def gauge(shape, target):
    """Hidden evaluation: a distinct edge must match each design rail in either orientation."""
    errors = {}
    selected = set()
    for owner, rail in target["seam"].items():
        samples = [rail[i:i+3] for i in (0, 3, 6)]
        def error(e):
            points = [e[k] for k in ("start_mm", "middle_mm", "end_mm")]
            return min(max(map(dist, samples, seq)) for seq in (points, points[::-1]))
        edge = min(shape["edges"], key=error)
        errors[owner] = error(edge)
        selected.add(edge["id"])
    return dict(seam_sample_errors_mm=errors, max_error_mm=max(errors.values()),
                matched=(len(shape["faces"]) == 1 and len(selected) == len(errors)
                         and max(errors.values()) < .001))


def compact(result):
    if "step_derivatives" not in result:
        return {"issue": result.get("issue", "Unavailable")}
    data = {k: result[k] for k in ("owners", "points", "edges", "spa_gap", "closest_frames", "step_derivatives")}
    data["pairs"] = []
    for pair in result["edge_pairs"]:
        keys = (pair["first"], pair["second"])
        a, b = (result["edges"][k] for k in keys)
        p, q, r, s = a["ends"] + b["ends"]
        pts = result["points"]
        if dist(pts[p], pts[r]) + dist(pts[q], pts[s]) > dist(pts[p], pts[s]) + dist(pts[q], pts[r]):
            r, s = s, r
        vectors = [[y-x for x, y in zip(u, v)] for u, v in (
            (pts[p], pts[r]), (a["middle_mm"], b["middle_mm"]), (pts[q], pts[s]))]
        variation = max(dist(vectors[0], v) for v in vectors)
        chord = [y-x for x, y in zip(pts[p], pts[q])]
        shift = abs(sum(a*b for a, b in zip(vectors[0], chord))) / dist(pts[p], pts[q])
        data["pairs"].append([*keys, pair["minimum_mm"], shift, variation, p, r])
    data["columns"] = ["first", "second", "边间最小距离mm", "沿第一条弦的错位mm", "起中终位移变化mm", "start", "end"]

    def rounded(obj):
        if isinstance(obj, float):
            return round(obj, 8)
        if isinstance(obj, dict):
            return {k: rounded(x) for k, x in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [rounded(x) for x in obj]
        return obj
    return rounded(data)


def comparison(prompt):
    """Deduplicate measurements across overlapping pair queries. Keep all pairs in observation order."""
    summary = {}
    pairs = []
    for obs in prompt["observations"]:
        record = obs["result"]
        if "step_derivatives" not in record:
            continue
        for owner, frames in record.pop("step_derivatives").items():
            for key, field in frames.items():
                edge = record["edges"][key]
                summary[key] = [owner, edge["length_mm"], *edge["ends"], field["curve_curvature_per_mm"],
                                field["principal_per_mm"], field["position_mm"], field["tangent"], field["normal"]]
        columns = record.pop("columns")
        pairs.extend(record.pop("pairs"))
        record.pop("points")
        record.pop("edges")
    if summary:
        prompt["edge_fields"] = ["面", "弧长mm", "起点", "终点", "边曲率/mm", "面主曲率/mm", "中点", "切向", "法向"]
        prompt["edges"] = summary
        prompt["pair_fields"] = columns
        prompt["pairs"] = pairs
    return summary


def edge_table(prompt):
    return {k: dict(owner=v[0], length=v[1], endpoints=v[2:4], curvature=v[4],
                    principal=v[5], midpoint=v[6], tangent=v[7], normal=v[8])
            for k, v in prompt["edges"].items()}


def sample_ranges(rows):
    result = {}
    for owner, obs in rows.items():
        samples = [e[k] for e in obs["edges"] if e["kind"] == "free"
                   for k in ("start_mm", "middle_mm", "end_mm")]
        if samples:
            result[owner] = [[min(axis), max(axis)] for axis in zip(*samples)]
    return result


def overview(ranges):
    """Synthetic directory comparison. All unordered pairs, no hidden seam input."""
    from itertools import combinations
    pairs = list(combinations(ranges, 2))
    overlaps = []
    for left, right in pairs:
        shared = [max(0., min(b, d) - max(a, c)) for (a, b), (c, d) in zip(ranges[left], ranges[right])]
        overlaps.append(dict(first=left, second=right, common_span_xyz_mm=shared))
    return dict(sample_ranges_xyz_mm=ranges, comparisons=overlaps)


def focus(prompt, choice, measured):
    """Present both sides of a model-selected comparison without discarding other observations."""
    names = [choice.get(k) for k in ("first", "second")]
    if not all(isinstance(k, str) for k in names) or not any(set(names) == set(p) for p in measured):
        raise ValueError("Unobserved support comparison")
    edges = {k: v for k, v in prompt["edges"].items() if v[0] in names}
    pairs = [row for row in prompt["pairs"] if row[0] in edges and row[1] in edges]
    return dict(edges=edges, pairs=pairs)


def question(overview, spec):
    lines = [spec, '各方向实测跨度和共同覆盖长度（mm），按列比较同一方向的数据。']
    lines.append('对象 | X | Y | Z')
    def row(label, values):
        lines.append(label+' | '+' | '.join(f'{v:.3f}' for v in values))
    for k, ranges in overview['sample_ranges_xyz_mm'].items():
        row(k+' 跨度', [b-a for a,b in ranges])
    for pair in overview['comparisons']:
        row(pair['first']+'与'+pair['second']+'的重叠', pair['common_span_xyz_mm'])
    lines.append('根据任务目标判断长边走向和需要接续的两片，引用跨度和共同覆盖长度。返回 JSON 字段 axis、span_mm、common_mm、first、second，后两项为面号。')
    return "\n".join(lines)


def citation(overview, choice):
    axis = choice.get("axis")
    if axis not in ("X", "Y", "Z"):
        return "请注明引用哪列实测数据，axis 为 X、Y 或 Z。"
    i = "XYZ".index(axis)
    for pair in overview["comparisons"]:
        a, b = pair["first"], pair["second"]
        if [choice.get("first"), choice.get("second")] not in ([a, b], [b, a]):
            continue
        common = round(pair["common_span_xyz_mm"][i], 3)
        if common != choice.get("common_mm"):
            return f"{a} 和 {b} 在 {axis} 投影的实测重叠是 {common} mm，请核实引用。"
        return ""
    return "只可比较目录里的面对。"


def compare_edges(page, spec, gap_measure):
    lines = [spec, f'两支撑面之间实测最短距离{gap_measure:.3f} mm。']
    for i, (a,b,gap,shift,delta,*_) in enumerate(page['pairs']):
        x,y=page['edges'][a][1], page['edges'][b][1]
        lines.append(f'方案{label(i)}：弧长{x:.3f}和{y:.3f}，沿弦错位{shift:.3f}，间距{gap:.3f}，位移变化{delta:.3f}')
    lines.append('选择两条内侧长曲边作为补片的接缝。只返回 JSON 字段 gap_mm 表示所选边对间距、option 表示该行的字母。')
    return "\n".join(lines)


def label(index):
    # At most eight edges per side.
    return "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"[index]


def selected_pair(page, reply):
    for i, row in enumerate(page["pairs"]):
        if label(i) == reply.get("option") and round(row[2], 3) == reply.get("gap_mm"):
            return dict(zip(("first", "second", "gap_mm", "shift_mm", "variation_mm", "start", "end"), row))
    raise ValueError("所选行标识和引用间距与测量表不一致，请核对同一行。")


def displacements(observations, selection):
    """Return vectors in a common traversal, preserving measured reference identity."""
    a, b = selection["first"], selection["second"]
    for obs in observations:
        row = obs["result"]
        if obs["tool"] != "cad.precision" or not {a, b} <= row.get("edges", {}).keys():
            continue
        def samples(key, start):
            edge = row["edges"][key]
            first, last = edge["ends"]
            if first != start:
                first, last = last, first
            if first != start:
                raise ValueError("Endpoint does not belong to measured edge")
            return (row["points"][first], edge["middle_mm"], row["points"][last])
        points = zip(samples(a, selection["start"]), samples(b, selection["end"]))
        return [[round(y-x, 8) for x, y in zip(p, q)] for p, q in points]
    raise ValueError("Missing measured displacement")
