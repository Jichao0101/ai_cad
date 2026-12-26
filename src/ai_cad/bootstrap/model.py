"""Bind one reviewed Skill and model identity to a scoped planning session."""
from hashlib import sha256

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
