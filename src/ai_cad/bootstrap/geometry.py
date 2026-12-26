"""Static read-only CAD bindings. No paths or COM identities in tool arguments."""
from dataclasses import asdict
from functools import partial

from ai_cad.backends.catia.reader import Source
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint


def geometry(source: Source):
    common = dict(
        backend="cad", effect="读取指定只读副本", recovery="文档、版本或角色变化后重新绑定",
        version=fingerprint([source.document, source.version, sorted((asdict(r) for r in source.roles), key=lambda r: r["role"])]),
        requires=("已绑定的标准 V5", "只读副本", "允许的角色 " + ", ".join(sorted(r.role for r in source.roles))),
        failures=("wrong_document_or_session", "environment_unverified", "unbound_role",
                  "invalid_request_or_version", "duplicate_target", "no_match", "ambiguous",
                  "incomplete_evidence"))
    tools = (
        Tool(name="cad.topology", description="查询曲面拓扑和边的归属证据",
             inputs=("surface:role",), outputs=("faces", "edges", "frame", "continuity"),
             checks=("边界类型", "共享边两面引用", "测量单位 mm 和 mm²"), **common),
        Tool(name="cad.distance", description="测量两曲面间的最小距离和最近点",
             inputs=("first:role", "second:role"),
             outputs=("minimum_mm:mm", "first_mm", "second_mm", "delta_mm", "frame"),
             checks=("距离与最近点坐标一致",), **common),
    )
    roles = tuple(sorted(role.role for role in source.roles))
    return tuple(Binding(tool, partial(source.read, tool.name.split(".")[1]), unavailable=source.unavailable, roles=roles)
                 for tool in tools)
