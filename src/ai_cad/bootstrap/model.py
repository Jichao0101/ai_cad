"""Bind one reviewed Skill and model identity to a scoped planning session."""
from dataclasses import asdict
from hashlib import sha256
import json
from http.client import HTTPSConnection
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

from ai_cad.application.stages import StagePlan

from ai_cad.backends.model.chat import local_chat, planner, request_json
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


def design_model():
    if not getattr(sys, "frozen", False):
        url = os.environ.get("AICAD2_LOCAL_URL")
        return local_chat(url,os.environ.get("AICAD2_LOCAL_MODEL","")) if url else None
    from ai_cad.deployment.catia.installation import model_key
    path = Path(os.environ["AICAD2_INSTALLATION"]).resolve(strict=True)
    registration = json.loads(path.read_text(encoding="utf8"))
    if Path(registration["root"]).resolve() != Path(sys.executable).resolve().parent:
        raise ValueError("模型配置与安装位置不一致。")
    settings = registration["settings"]
    url, name = settings["endpoint"], settings["model"]
    if settings["mode"]=="local":
        return local_chat(url.replace("://localhost:","://127.0.0.1:"),name) if name else None
    parts = urlsplit(url)
    if (settings["mode"]!="cloud" or parts.scheme!="https" or not parts.hostname or
            parts.username is not None or parts.query or parts.fragment or not name):
        raise ValueError("开发模型地址不正确。")
    key = model_key(path.parent,settings)

    def invoke(messages):
        connection = HTTPSConnection(parts.hostname, parts.port, timeout=90)
        return request_json(connection,parts.path.rstrip("/")+"/chat/completions",name,messages,key)

    return invoke
