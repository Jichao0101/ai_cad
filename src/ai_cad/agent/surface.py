"""Bounded graph proposals. No geometry classifier, method ranking or CAD calls."""
import json
from ai_cad.workflow.dynamic.surface import revise, verify_focus


CONTRACT = """仅返回JSON对象，包含reason（本轮依据，指出局部测量位置、问题与调整理由）、
steps（操作行数组，单行也须为二维数组）。每行第一个字段是自定唯一英文字母数字ID，后续引用ID，不得引用未创建对象。
以下为允许的原子接口，按需要自由组合，数组中小写变量均须换成实参。
[id,"extract","A"或"B"] 提取一条已授权支撑边，方向按首条提取边对齐。
[id,"point",曲线ID,比例0至1] 取点。
[id,"between",点ID,点ID,严格介于0和1的比例] 插值点。
[id,"spline",[点ID,...]] 2至12个不同点，开曲线。
[id,"loft",[截面曲线ID,...],[引导曲线ID,...]] 至少两截面，0至2条引导线连接首尾截面端点且贯穿中间截面。
[id,"fill",[曲线ID,...]] 依次围成闭环，至少三条。
[id,"blend",已提取边ID,已提取边ID,[连续阶,连续阶],[张力,张力]] 两侧连续阶分别1相切或2曲率，张力0.6至1.4。
[id,"join",放样面ID,放样面ID] 两片须共享一条曲线，各接一条不同支撑边。
输出最后一行的面，必须关联A、B两条边。最终到原边的偏差将由CAD实测，不得编造读数。最多24行，无闲置行。保留历史候选，不得只改名重试。
实测位置沿各边归一化弧长，位置顺序见坐标，曲率差单位1/mm，角度单位度，长度单位毫米。
试算预览仅是横截面估计，unit_reference是单位张力基线。"""


def propose_surface(ask, goal, frames, history, *, record=None):
    evidence = dict(supports=dict(zip(("A","B"),frames,strict=True)),
                    trials=[{k:v for k,v in row.items() if k not in ("peak","estimate")} for row in history])
    def compact(data):
        return json.dumps(json.loads(json.dumps(data),parse_float=lambda f:round(float(f),9)),
                          ensure_ascii=False,allow_nan=False,separators=(",",":"))
    prompt = "证据数据："+compact(evidence)+"\n"+goal+"\n"+CONTRACT
    prompt += "\n每次提交一个结果。reason只说明设计意图，检验数值由执行端提供。A和B是输入别名，仅供extract使用。"
    if history and history[-1]["local"]:
        prompt += ('附加字段focus为数组[上一轮stations中某个测点的id字符串,指标名]。'
                   '只需引用测点id，系统会自动绑定实测值，指标名为normal_deg、gap_mm或curvature_jump_per_mm。'
                   '根据该实测结果改动步骤或参数。')
    else:
        prompt += "仅提出本轮的构造，其他方案待取得测量后另行决定。"
    feedback = ""
    if history:
        prompt += ("只提交变更！返回keep（从上次steps开头保留几行，整数0至原行数减一），steps只写其后的替换行。"
                   "保留的操作使用上一轮已执行行的ID，替换行仅能引用已保留或新创建的ID。")
    for attempt in range(1,4):
        reply = ask(prompt+feedback)
        try:
            if not isinstance(reply.get("reason"),str) or not reply["reason"].strip():
                raise ValueError("reason required")
            spec = revise(history,reply.get("keep",0),reply.get("steps"))
            citation = reply.get("focus")
            measured = None
            if history and history[-1]["local"]:
                measured = verify_focus(citation,history[-1]["local"])
            elif citation is not None:
                raise ValueError("No previous stations")
            if any(row["settings"]==spec for row in history):
                raise ValueError("Already tried these operations and settings")
            if record:
                record(dict(attempt=attempt,accepted=True,keep=reply.get("keep",0),measurement=measured))
            return spec,citation
        except ValueError as error:
            if record:
                record(dict(attempt=attempt,accepted=False,problem=str(error)))
            feedback = "\n上次计划在执行前被拒绝："+str(error)+"。请根据接口约束重新提交。"
    raise ValueError("No admissible surface plan in proposal budget")
