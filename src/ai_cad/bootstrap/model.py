"""Bind one reviewed Skill and model identity to a read-only planning session."""
from hashlib import sha256

from ai_cad.backends.model.chat import local_chat, planner
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint


def decision_binding(skill, model, provider, invoke):
    instructions, decide = planner(skill, invoke)
    version = fingerprint([model, provider, instructions])
    return Binding(Tool("model.decide", "model", "CAD 只读决策", version=version), decide, read_only_planner=True)


def local_model(skill, url, model):
    return decision_binding(skill, model, sha256(url.encode()).hexdigest(), local_chat(url, model))
