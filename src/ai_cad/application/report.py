"""Local stage evidence beside the bound candidates. The checkpoint remains authoritative."""
from dataclasses import asdict
from html import escape
import json
from pathlib import Path

from ai_cad.contracts.parameter import number
from ai_cad.workflow.nodes.review import report_id


STATUS = {"review": "等待审阅", "accepted": "已确认", "stopped": "已停止", "rejected": "已拒绝"}
ASSESSMENT = {"area_outside_limits": "面积超限", "feasible": "在约束内", "geometry_failed": "几何检查失败",
              "incomplete_evidence": "证据不足", "trial_ready": "几何已读回", "check_failed": "检查失败"}


def selection(view):
    if view.get("comparison"):
        return view["comparison"].get("selected")
    current = view["observations"][view.get("revision_start", 0):]
    if any(o["tool"]=="cad.patch_trial" for o in current):
        return None
    results = [o for o in current if o["result"].get("artifact")]
    if not results or results[-1]["result"]["status"] != "trial_ready":
        return None
    # Within a round the last successful chain may replace failed trials, not independent successes.
    chain = [o for o in results if o["result"]["status"] == "trial_ready"]
    if any(b["args"].get("parent") != a["result"]["artifact"] for a, b in zip(chain, chain[1:])):
        return None
    last = chain[-1]["result"]
    return {**{k: last[k] for k in ("artifact", "operation_id", "version")},
            "trial_only": any(o.get("step", {}).get("trial_only", False) for o in chain)}


def evidence(task, view):
    rows = []
    for i, record in enumerate(view["observations"]):
        result = record["result"]
        step = record.get("step", {})
        row = {"operation": record["tool"], "arguments": record["args"], "status": result["status"],
               "previous_round": i < view.get("revision_start", 0),
               "parameters": step.get("parameters", {}), "checks": step.get("checks", []),
               "feedback": record.get("feedback"), "failed_attempt": record.get("failed_attempt")}
        for key in ("operation_id", "artifact", "version", "parent_version", "readback", "reason",
                    "breakpoints", "closure", "region"):
            if key in result:
                row[key] = result[key]
        if record["tool"] in ("cad.patch_evidence","cad.patch_compare","cad.patch_preview"):
            row["measurement"]=result
        rows.append(row)
    return {"run": view["run_id"], "input": task.document, "input_version": task.input_version,
            "outcome": view["outcome"], "reason": view.get("reason"), "report_id": report_id(view),
            "stage": 1 + len(view.get("revisions", [])), "review_history": view.get("revisions", []),
            "decision": view.get("approval"), "refusal": view.get("refusal"),
            "rule": asdict(task.study) if task.study else None, "records": rows,
            "comparison": view.get("comparison"), "remaining": view["remaining"],
            "candidate": selection(view) if view["outcome"] in ("review", "accepted") else None,
            "unverified": ["客户工程规则及 DS 验收", "后续工序实际可用性", "未采样位置的接缝连续性"]}


def render(data, details):
    def cell(value):
        return "<td>" + escape(str(value if value is not None else "—")) + "</td>"

    def measured(value):
        return f"{value:.9g}" if number(value) else None

    names = {"cad.extrapolate": "外推", "cad.fill": "填充", "cad.extract": "提取",
             "cad.join": "连接", "cad.stitch": "修补面缝合", "cad.split": "分割", "cad.section": "截面求交",
             "cad.trim_strip": "辐条截断", "cad.extend_strip": "重构至对称面", "cad.join_strip": "连接轮圈",
             "cad.rim_crossings": "半圈两端外推", "cad.rim_stations": "截面站位",
             "cad.rim_trim": "连续半圈引导线分割", "cad.rim_sections": "轮圈截线与外侧极值",
             "cad.rim_placement": "轮圈三站定位", "cad.section_sources": "两端截线提取",
             "cad.twelve_material": "十二点材料偏置",
             "cad.half_rim": "连续半圈提取",
             "cad.local_origin": "局部原点", "cad.local_axes": "关联轴系",
             "cad.projected_gap": "极值点与法向投影线", "cad.reference_plane": "关联辅助面",
             "cad.pair_midpoints": "点对中点", "cad.symmetry_plane": "关联对称面",
             "cad.thicken": "单侧加厚", "cad.mirror_solid": "实体镜像"}
    sources = {"trial": "本次试验", "specified": "明确指定", "calculated": "计算", "searched": "搜索"}
    comparison = data.get("comparison") or {}
    assessment = {r["artifact"]: r["assessment"] for r in comparison.get("candidates", [])}
    winner = (data["candidate"] or {}).get("artifact")
    rows = []
    notes = []
    rule = data.get("rule")
    if rule:
        direction = {"maximize": "优先较大面积", "minimize": "优先较小面积", "": "未指定排序偏好"}
        notes.append(f"允许面积 {rule['minimum_mm2']:g}–{rule['maximum_mm2']:g} mm²，"
                     f"{direction[rule['preference']]}。依据为 {rule['source']}。")
    for revision in data["review_history"]:
        notes.append("上轮修改意见　" + revision["opinion"])
    if data.get("decision"):
        actor = data["decision"]["actor"]
        notes.append("审阅身份　" + ("自动化测试，仅验证流程" if actor == "automated-fixture-only" else actor))
    for r in data["records"]:
        if r["operation"]=="cad.patch_compare":
            for diff in r["measurement"].get("differences",[]):
                a,b=diff["pair"]
                notes.append(f"候选 {a[:10]} 与 {b[:10]} 的面内双向采样差异最大 {diff['sampled_max_mm']:.6g} mm，共 {diff['samples']} 点。")
                for direction,title in (("forward","前者到后者"),("reverse","后者到前者")):
                    if direction in diff:
                        sample = diff[direction]
                        xyz = ", ".join(f"{v:.5g}" for v in sample["peak"]["xyz"])
                        notes.append(f"{title}均方根距离 {sample['rms_mm']:.6g} mm，"
                                     f"最大偏差位置 ({xyz}) mm。")
        key = r.get("artifact")
        if not key:
            continue
        result = r["readback"]
        status = assessment.get(key, r["status"])
        args = r["arguments"]
        label = "此前试算" if r["previous_round"] else "本次选中" if key == winner else "保留记录"
        parameters = [f"{p['value']:g} {p['unit']}（{sources.get(p['source'], p['source'])}）"
                      for p in r["parameters"].values()]
        operation = names.get(r["operation"], r["operation"])
        if r["operation"] == "cad.rim_crossings":
            for k, clock in (("twelve", 12), ("six", 6)):
                tip = result["extensions"][k]
                notes.append(f"{clock} 点端外推 {tip['actual_mm']:.7g} mm，"
                             f"沿局部正 Y 方向越过对称面 {tip['end_mm']:.7g} mm。仅用于求交。")
        if r["operation"] == "cad.rim_stations":
            for k, clock in (("twelve", 12), ("nine", 9), ("six", 6)):
                row = result["stations"][k]
                notes.append(f"{clock} 点坐标 {row['point_mm']} mm，"
                             f"截面残差 {row['residual_mm']:.5g} mm，曲线距离 {row['curve_gap_mm']:.5g} mm。")
        if r["operation"] == "cad.rim_sections":
            notes.append("按《方向盘设计流程》第 15–16 页取本次局部截面。外侧极值与引导线站位分别测量，材料偏距待确定。")
            for k, clock in (("twelve", 12), ("nine", 9), ("six", 6)):
                row = result["extrema"][k]
                u, v = row["uv_mm"]
                notes.append(f"{clock} 点 {row['plane']} 截面外侧极值（径向坐标、轴向坐标）"
                             f"为（{u:.6f}，{v:.6f}）mm，距站位 {row['station_delta_mm']:.6f} mm，"
                             f"站位距引导线 {row['guide_gap_mm']:.6g} mm。")
            c = result["center12"]
            if c["center_uv_mm"] is not None:
                label = "圆" if c["status"] == "circle" else "椭圆"
                u, v = c["center_uv_mm"]
                basis = "原生圆弧共心、等径且覆盖整圈" if c["method"] == "native" else f"{c['samples']} 个截线采样点符合{label}"
                notes.append(f"十二点闭环{basis}，中心（{u:.6f}，{v:.6f}）mm，"
                             f"至外侧极值距离 L1 为 {c['l1_mm']:.6f} mm。")
            else:
                reason = {"missing": "未定位到极值所属的边", "open": "截线存在开口",
                          "ambiguous": "截线分支或候选环不唯一", "undersampled": "闭环采样不足",
                          "wrong_region": "轮廓超出十二点区域", "degenerate": "约束无法确定唯一中心",
                          "non_elliptic": "闭环采样未形成椭圆约束", "coverage": "采样顺序未覆盖完整一圈",
                          "inconsistent": "闭环采样与同一圆或椭圆不一致"}[c["status"]]
                if c["edge_count"]:
                    notes.append(f"十二点闭环共 {c['edge_count']} 条边，周长 {c['perimeter_mm']:.6f} mm。")
                notes.append(f"十二点中心待定。{reason}。暂不生成中心和 L1，依赖中心的草图需补充定位依据。")
        if r["operation"] == "cad.rim_placement":
            origin = "本次明确指定的十二点中心" if result["origin"] == "explicit" else "本件截线中心"
            notes.append(f"采用{origin}，与外侧极值的距离 L1 为 {result['length_mm']:.6f} mm。"
                         f"按各站给定高度向内定位，再下移 {result['drop_mm']:g} mm，最后保留一位小数。")
            for k, clock in (("twelve", 12), ("nine", 9), ("six", 6)):
                u, v = result["centers_uv_mm"][k]
                x, z = result["targets_uv_mm"][k]
                notes.append(f"{clock} 点原中心（{u:.6f}，{v:.6f}）mm，定位点（{x:.1f}，{z:.1f}）mm，"
                             f"重开位置偏差 {result['errors_mm'][k]:.5g} mm。")
        if r["operation"] == "cad.section_sources":
            for k, clock in (("twelve", 12), ("six", 6)):
                values = [result["curves"][f"{k}_Source{i}"]["length_mm"] for i in range(1, 6)]
                notes.append(f"{clock} 点材料参考边弧长（mm）为 " + "、".join(f"{x:.6f}" for x in values) + "。")
            notes.append("知识树 V42 与 V44 分别给出样件叠层。第 44 行的检查对象及符号冲突，九点材料依据缺失。"
                         "参考边提取不代表已核定内侧或包覆厚度。")
        if r["operation"]=="cad.patch_trial":
            operation="曲面试算"
            spec=result['spec']
            display = " → ".join(row[1] for row in spec["steps"]) if spec.get("method")=="plan" else str(spec)
            notes.append(f"{label} {key[:10]}　{display}。保护检查 {result['protected']}。"
                         f"原生三点对应偏差 {result['correspondence_mm']} mm。")
            if result.get("quality"):
                q=result["quality"]
                m=q["peak"]
                notes.append(f"双向采样到边最大距离 {q['edge_residual_mm']:.6g} mm，"
                             f"等弧长间隙 {m['gap_mm']:.6g} mm，切线夹角 {m['tangent_deg']:.6g}°，"
                             f"法向夹角 {m['normal_deg']:.6g}°，曲率差 {m['curvature_jump_per_mm']:.6g} mm⁻¹。"
                             "各项为分站采样，工程连续性待核。")
                for check in q["checks"]:
                    if check.get("internal"):
                        joint=check["peak"]
                        notes.append(f"片间接缝最大间隙 {joint['gap_mm']:.6g} mm，"
                                     f"法向夹角 {joint['normal_deg']:.6g}°，曲率差 {joint['curvature_jump_per_mm']:.6g} mm⁻¹。")
            elif result.get("reason"):
                notes.append(str(result["reason"]))
        if r["operation"] == "cad.twelve_material":
            layers = result["layers_mm"]
            notes.append(f"十二点皮革 {layers['leather']:g} mm、垫子 {layers['mat']:g} mm、"
                         f"发泡 {layers['foam']:g} mm，合计 {result['total_mm']:g} mm。"
                         "按最近点对检查局部方向，整条曲线内侧及成品包覆仍待核对。")
            for i in range(1, 6):
                key = f"twelve_Source{i}"
                row = result["offsets"][key]
                direction = "朝向中心" if row["toward"] else "背离中心"
                correction = "，试算后翻向" if result["flipped"][key] else ""
                notes.append(f"十二点第 {i} 条实测最小距离 {row['minimum_mm']:.6f} mm，{direction}{correction}。")
        if r["operation"] == "cad.rim_trim":
            notes.append(f"依据《{result['rule']}》，以外推前半圈 {result['raw_mm']:.6f} mm 为基准，"
                         "两端站位各向内取 15%，九点向两侧各取 20%。")
            for k, clock in (("twelve", 12), ("nine", 9), ("six", 6)):
                guide = result["guides"][k]
                cuts = "、".join(f"{v:.6f}" for v in guide["cuts_mm"])
                notes.append(f"{clock} 点切口距原十二点侧起端 {cuts} mm，"
                             f"保留弧长 {guide['length_mm']:.6f} mm，最大偏差 {guide['max_error_mm']:.5g} mm。")
        if r["operation"] == "cad.half_rim":
            chain = result["chain"]
            notes.append(f"从 {chain['scanned']} 条边中按局部轴系、端点连通与九点位置选出 "
                         f"{result['constraint_count']} 条边。半圈弧长 {result['curve_mm']:.6f} mm，"
                         f"九点至引导线距离 {result['seed_gap_mm']:.6g} mm。"
                         "当前以采样轴向偏差最小为选路依据，尚未判定设计分段。")
        if r["operation"] == "cad.local_origin":
            if "origin_mm" in result:
                notes.append(f"原点坐标 {result['origin_mm']} mm。法线两端按最近点至对称面的距离"
                             f"各延伸 {result['span_mm']:.9f} mm。最大支撑偏差 "
                             f"{max(result['support_errors_mm']):.4g} mm。")
            else:
                notes.append("交点数量不唯一，暂停建立轴系。")
        if r["operation"] == "cad.local_axes" and "references" in result:
            notes.append("原点、Y 轴和 Z 轴依次引用 " + "、".join(result["references"])
                         + f"。正交误差 {result['orthogonality_error']:.4g}。车辆方向和底部区域待核。")
        if r["operation"] == "cad.projected_gap":
            notes.append(f"极值候选顶点 {result['candidate_count']} 个，"
                         f"辅助面到指定曲面的独立最短距离 {result['minimum_distance_mm']:.9f} mm。")
            if "line_length_mm" in result:
                notes.append(f"投影线长 {result['line_length_mm']:.9f} mm，"
                             f"最大几何残差 {result['maximum_residual_mm']:.4g} mm。"
                             "本项仅检查选侧、距离和几何引用，辅助面位置的工程依据另验。")
            elif result.get("reason") == "no_unique_nearest_extremum":
                notes.append("未找到唯一符合最短距离的极值点，已停止构造投影线。")
            else:
                notes.append("上游基准发生变化，距离线待复核。")
        if "solid" in result:
            solid = result["solid"]
            notes.append(f"{operation}　体积 {solid['volume_mm3']:.6g} mm³，外表面积 {solid['area_mm2']:.6g} mm²，"
                         f"两侧表面最小距离 {solid['minimum_mm']:.6g} mm。依据为{result['basis']}。")
            if result.get("pending"):
                notes.append("待核实　" + "、".join(result["pending"]))
        audit = result.get("protected_regions", {})
        protection = "、".join(
            f"{role}（{item.get('faces', 0)} 面，{item.get('edges', 0)} 边，"
            + ("采样一致" if item["passed"] else "需核查")
            + (f"，{item['unresolved_owners']} 边归属未明" if item.get("unresolved_owners") else "") + "）"
            for role, item in sorted(audit.items()))
        values = (label, str(key) + ".CATPart", args.get("surface", args.get("cutter")),
                  " ".join([operation, *parameters]), measured(result.get("surface", result.get("solid", {})).get("area_mm2")),
                  measured(result.get("section", {}).get("length_mm")),
                  measured(result.get("seam", {}).get("max_deviation_mm")),
                  protection or "无逐区读数", ASSESSMENT.get(status, status))
        rows.append("<tr>" + "".join(map(cell, values)) + "</tr>")
    overview = "".join("<p>" + escape(note) + "</p>" for note in notes)
    summary = "、".join(data["unverified"])
    title = f"试算检查报告 · 第 {data['stage']} 轮 · {STATUS[data['outcome']]}"
    if "checkpoint" in data:
        title = escape(data["checkpoint"]["stage"]) + " · " + title
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>{title}</title>
<style>body{{max-width:1100px;margin:3em auto;font:16px/1.65 system-ui;color:#19334a;padding:0 1em}}
table{{border-collapse:collapse;width:100%}}th,td{{text-align:left;padding:.6em;border:1px solid #cbd7dd}}
th{{background:#e7f2f4}}pre,td,p{{white-space:pre-wrap;overflow-wrap:anywhere}}pre{{background:#f5f7f9;padding:1em}}</style>
<h1>{title}</h1><p>输入文档　{escape(data['input'])}<br>输入版本　{escape(data['input_version'])}
<br>报告标识　{data['report_id']}</p>
{overview}<p>待核实　{escape(summary)}</p><h2>候选与检查</h2>
<table><tr><th>用途</th><th>组件</th><th>区域</th><th>操作</th><th>面积 mm²</th><th>截线长度 mm</th>
<th>接缝采样最大偏差 mm</th><th>保护面</th><th>结论</th></tr>{''.join(rows)}</table>
<p>空白测量以横线表示。试算确认仅适用于所列版本及检查范围。</p>
<details><summary>展开完整取值、读回与审阅记录</summary><pre>{escape(details)}</pre></details></html>"""


def stage_files(root, task, view, *, verify=False, checkpoint=None):
    folder = Path(root)
    if folder.resolve(strict=True) != folder:
        raise ValueError("Stage directory changed")
    data = evidence(task, view)
    if checkpoint:
        data["checkpoint"] = checkpoint.record()
    raw = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
    base = f"stage-{view['run_id']}-{data['stage']}-{view['outcome']}"
    for suffix, content in ((".json", raw), (".html", render(data, raw))):
        path = folder / (base + suffix)
        if path.resolve() != path:
            raise ValueError("Unexpected report path")
        if verify or path.exists():
            if path.read_bytes() != content.encode("utf8"):
                raise ValueError("Stage report changed")
        else:
            with path.open("xb") as stream:
                stream.write(content.encode("utf8"))
    return path
