"""Bounded graph proposals. No geometry classifier, method ranking or CAD calls."""
import json
from ai_cad.workflow.dynamic.surface import compile_surface, verify_focus


CONTRACT = """仅返回JSON对象，包含reason（本轮依据，指出局部测量位置、问题与调整理由）、
steps（完整操作数组）。每行第一个字段是自定唯一英文字母数字ID，后续引用ID，不得引用未创建对象。
以下为允许的原子接口，按需要自由组合，数组中小写变量均须换成实参。
[id,"extract","A"或"B"] 提取一条已授权支撑边，方向按首条提取边对齐。
[id,"point",曲线ID,比例0至1] 取点。
[id,"between",点ID,点ID,严格介于0和1的比例] 插值点。
[id,"spline",[点ID,...]] 2至12个不同点，开曲线。
[id,"loft",[截面曲线ID,...],[引导曲线ID,...]] 至少两截面，0至2条引导线连接首尾截面端点且贯穿中间截面。
[id,"fill",[曲线ID,...]] 依次围成闭环，至少三条。
[id,"blend",已提取边ID,已提取边ID,[连续阶,连续阶],[张力,张力]] 两侧连续阶分别1相切或2曲率，张力0.6至1.4。
[id,"join",放样面ID,放样面ID] 两片须共享一条曲线，各接一条不同支撑边。
输出最后一行的面，必须关联A、B两条边。最终到原边的偏差将由CAD实测，不得编造读数。每次尽量只用3至9行，最多24行，无闲置行。保留历史候选，不得只改名重试。
实测位置沿各边归一化弧长，位置顺序见坐标，曲率差单位1/mm，角度单位度，长度单位毫米。
试算预览仅是横截面估计，unit_reference是单位张力基线。"""


def propose_surface(ask, goal, frames, history):
    evidence = dict(supports=dict(zip(("A","B"),frames,strict=True)),
                    trials=[{k:v for k,v in row.items() if k not in ("peak","estimate")} for row in history])
    def compact(data):
        return json.dumps(json.loads(json.dumps(data),parse_float=lambda f:round(float(f),9)),
                          ensure_ascii=False,allow_nan=False,separators=(",",":"))
    prompt = "证据数据："+compact(evidence)+"\n"+goal+"\n"+CONTRACT
    prompt += "\n本轮仅构造一个面或者两片拼接的一个结果。reason仅写定性目的，不写数字。提取结果是完整曲线，可直接引用为边界。优先选择尽可能少的操作行，达到目的即停止，无需封闭实体。"
    if history and history[-1]["local"]:
        prompt += ('附加字段focus为数组[上一轮stations中某个测点的id字符串,指标名]。'
                   '只需引用测点id，系统会自动绑定实测值，指标名为normal_deg、gap_mm或curvature_jump_per_mm。'
                   '根据该实测结果改动步骤或参数。')
    else:
        prompt += "仅提出本轮的构造，其他方案待取得测量后另行决定。"
    feedback = ""
    if history:
        prompt += ("只提交变更！返回keep（从上次steps开头保留几行，整数0至原行数减一），steps只写其后的替换行。"
                   "请优先尝试最少的新行。若只改参数，保留到首个变化行之前。删除无用中间步骤。"
                   "精确使用工具类型：extract就是原边曲线。point及between返回点，不能作为曲线。"
                   "优先考虑满足目标的操作本身支持哪些约束。")
    for _ in range(3):
        reply = ask(prompt+feedback)
        try:
            if not isinstance(reply.get("reason"),str) or not reply["reason"].strip():
                raise ValueError("reason required")
            steps = reply.get("steps")
            if not isinstance(steps,list) or len(steps)>24:
                raise ValueError("提交单一方案，最多24行")
            spec = revise(history,reply.get("keep",0),steps)
            citation = reply.get("focus") if history and history[-1]["local"] else None
            if history and history[-1]["local"]:
                verify_focus(citation,history[-1]["local"])
            if any(row["settings"]==spec for row in history):
                raise ValueError("Already tried these operations and settings")
            return spec,citation
        except ValueError as error:
            feedback = "\n上次计划未执行。请精简并修正："+str(error)+"。本次尽量只新增一行，避免引入无用步骤。"
    raise ValueError("No admissible surface plan in proposal budget")


def revise(history,keep,rows):
    if rows and isinstance(rows[0],str):
        rows=[rows]
    prior = history[-1]["settings"]["steps"] if history else []
    if type(keep) is not int or keep<0 or (keep and keep>=len(prior)) or not rows or keep+len(rows)>24:
        raise ValueError("Invalid retained prefix or replacement length")
    # Resolve an explicit boundary alias only when its extract survived the edit.
    aliases = {r[2]:r[0] for r in prior[:keep] if r[1]=="extract"}
    def resolve(value):
        if isinstance(value,list):
            return [resolve(v) for v in value]
        return aliases.get(value,value) if isinstance(value,str) else value
    for row in rows:
        if not isinstance(row,list) or len(row)<3 or not isinstance(row[0],str) or row[0] in aliases:
            raise ValueError("Invalid or shadowed operation id")
    replacement = [row if row[1]=="extract" else row[:2]+resolve(row[2:]) for row in rows]
    return compile_surface(prior[:keep]+replacement)
