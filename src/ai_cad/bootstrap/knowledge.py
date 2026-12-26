"""Publish the pinned knowledge release through the tool catalog."""
from ai_cad.backends.knowledge.rules import Rule, Scope, compile_lookup
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.evidence import boundary_evidence


def knowledge(scope: Scope, records: tuple[Rule, ...]) -> Binding:
    edition, topics, lookup = compile_lookup(scope, records)
    return Binding(Tool("knowledge.lookup", "knowledge", "按主题检索工程依据。可查主题 " + ", ".join(topics),
                        inputs=("topic:str",), outputs=("decision", "selected", "sources", "conflicts"),
                        requires=("固定项目、阶段和版本",), checks=("出处", "适用范围", "替代关系"),
                        proceed_when=("decision", "resolved"),
                        failures=("missing", "conflict", "expected_topic_only"), version=edition,
                        effect="只读", recovery="适用范围或依据版本变化后重新查询"), lookup)


def boundary_context(*, roles=()):
    return Binding(Tool("evidence.boundary", "knowledge", "按用途汇总已有自由边观察、规则与检查工具",
                        inputs=("topic:str", "surface:role", "edge:observed_id"),
                        outputs=("assessment", "knowledge", "edge", "surface", "version", "checks", "missing"),
                        requires=("先查询当前版本曲面拓扑和适用主题",),
                        checks=("同一文档与版本", "自由边唯一", "规则版本", "只读工具可用性"),
                        failures=("invalid_evidence_request", "missing_observations", "unverified_free_edge"),
                        proceed_when=("assessment", "ready_for_review"),
                        kind="composite", effect="只读", recovery="输入或依据变更后重新收集证据"),
                   boundary_evidence, contextual=True, roles=roles)
