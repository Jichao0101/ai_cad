"""Bind one reviewed Skill and model identity to a scoped planning session."""
from dataclasses import asdict
from hashlib import sha256
import json

from ai_cad.application.stages import StagePlan

from ai_cad.backends.model.chat import local_chat, planner
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint


def decision_binding(skill, model, provider, invoke, *, trials=False):
    if type(trials) is not bool:
        raise ValueError("Explicit trial mode required")
    instructions, decide = planner(skill, invoke, trials=trials)
    version = fingerprint([model, provider, instructions])
    label = "CAD 授权试算" if trials else "CAD 只读决策"
    return Binding(Tool("model.decide", "model", label, version=version), decide, read_only_planner=not trials)


def local_model(skill, url, model, *, trials=False):
    return decision_binding(skill, model, sha256(url.encode()).hexdigest(), local_chat(url, model), trials=trials)


def plan_stages(skill, goal, key, document, version, policy, invoke):
    """Plan checkpoints before creating any trial. File and document identities stay local."""
    if not skill.strip() or not goal.strip() or not policy:
        raise ValueError("Missing planning context")
    request = {"goal": goal, "deliverables": [asdict(stage) for stage in policy]}
    proposal = invoke([
        {"role": "system", "content": skill + '\n本轮仅规划阶段。按交付依赖安排审阅点，每项一次。'
         '只返回 {"stages":["阶段名"]}，保留每个交付物的检查与确认。'},
        {"role": "user", "content": json.dumps(request, ensure_ascii=False, allow_nan=False)},
    ])
    return StagePlan.proposed(key, document, version, policy, proposal)
