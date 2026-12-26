"""Static read-only CAD bindings. No paths or COM identities in tool arguments."""
from dataclasses import asdict
from functools import partial

from ai_cad.backends.catia.reader import Source
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.openings import observe_openings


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


def opening_context(source: Source):
    roles = tuple(sorted(r.role for r in source.roles))
    tool = Tool("evidence.openings", "cad", "根据已观察的支撑面识别跨面自由边闭环。仅定位候选，开口用途另查依据。",
                kind="composite", outputs=("loops", "unresolved", "assessment"),
                version=fingerprint(["exact-support-v1", roles, source.version]),
                requires=("逐一查询以下角色的拓扑 " + ", ".join(roles),),
                checks=("同版本同坐标系", "端点重合", "自由边归属", "单一闭环"),
                proceed_when=("assessment", "candidate"), effect="只读",
                recovery="出现多解或证据不足时补查边界与用途")
    return Binding(tool, partial(observe_openings, roles=roles), contextual=True, roles=roles,
                   unavailable=source.unavailable)


def half_context(source, scope, rules):
    from ai_cad.domain.steering_wheel.half import observe

    if set(scope.roles) != {r.role for r in source.roles} or rules.tool.name != "knowledge.lookup":
        raise ValueError("Half-model scope does not match the released source")
    edition = rules.tool.version
    tool = Tool("evidence.half", "cad", "依据左右基准和支撑面观察推导对称面与轮圈连接边界",
                kind="composite", outputs=("decision", "left", "right", "normal_toward_left", "offset_mm:mm"),
                version=fingerprint(["half-v1", source.version, asdict(scope), edition]),
                requires=("查询 foam.interface", "观察所有基准与候选面的拓扑", scope.source),
                checks=("独立对称证据", "左右对应及唯一连接边", "非对称保护"),
                proceed_when=("decision", "candidate"), effect="只读，不能授权截断或镜像",
                recovery="核实设计方向、关联面和非对称例外")
    return Binding(tool, partial(observe, scope=scope, edition=edition), contextual=True, roles=scope.roles,
                   unavailable=source.unavailable)
