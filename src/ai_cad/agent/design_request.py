"""Parse the user instruction without sending paths or geometry to a model."""
import json
from math import isfinite
import re
from ai_cad.domain.steering_wheel.design import PARAMETERS


def intent(text, invoke=None):
    """Resolve explicit quantities or a direction. Leave ungrounded values unset."""
    if not text.strip():
        raise ValueError("请输入设计要求。")
    if re.search(r"不要|禁止|取消|暂不|无需",text):
        return dict(action="clarify",parameters={},origin="explicit",goal=text)
    if invoke:
        answer=invoke([{"role":"system","content":
            '只返回含 action 和 parameters 两个字段的 JSON 对象。action 取 inspect、build、fill、thin_baffle 或 clarify。'
            'parameters 必须为对象。没有明确数值时也要返回空对象 {}。只填写用户明确要求的数值，单位毫米、度或无量纲。无依据留空。合法参数为'
            +json.dumps(PARAMETERS,ensure_ascii=False)},
            {"role":"user","content":text}])
    else:
        params={}
        for key,label in PARAMETERS.items():
            matches=re.findall(re.escape(label)+r"(?:调整到|调整为|改为|设为|设置为|为|是|到|取|=|约|\s)*([+-]?\d+(?:\.\d+)?)",text)
            if len(set(matches))>1:
                raise ValueError("同一尺寸存在多个要求，请明确本次取值。")
            if matches:
                params[key]=float(matches[0])
        if re.search(r"薄一点|减薄|变薄",text) and "辐板" in text:
            action="thin_baffle"
        elif "填充" in text or "填满" in text:
            action="fill"
        elif params or re.search(r"构建|绘制|生成|建模|设计方向盘",text):
            action="build"
        elif re.search(r"检查|识别|查看|测量|核对",text):
            action="inspect"
        else:
            action="clarify"
        answer=dict(action=action,parameters=params)
    if not isinstance(answer,dict) or set(answer)!={"action","parameters"} or answer["action"] not in (
            "inspect","build","fill","thin_baffle","clarify"):
        raise ValueError("无法核定设计意图。")
    params=answer["parameters"]
    if not isinstance(params,dict) or set(params)-set(PARAMETERS):
        raise ValueError("存在未登记的参数。")
    numeric = re.sub(r"(?:12|6|9)\s*点", "", text)
    numbers={float(x) for x in re.findall(r"[+-]?\d+(?:\.\d+)?",numeric)}
    for k,v in params.items():
        if type(v) not in (int,float) or not isfinite(v) or v not in numbers:
            raise ValueError("参数未在用户要求中得到数值依据。")
    if re.search(r"厘米|公分|英寸|\d\s*(?:cm|in|m(?!m)|米)",text,re.I):
        raise ValueError("请将长度换算为毫米。")
    if answer["action"]=="thin_baffle" and set(params)-{"baffle_thickness_mm"}:
        raise ValueError("减薄请求与其他参数冲突。")
    if answer["action"] in ("build","fill") and numbers-set(params.values()):
        answer=dict(action="clarify", parameters={})
    return dict(**answer,origin="model" if invoke else "explicit",goal=text)
