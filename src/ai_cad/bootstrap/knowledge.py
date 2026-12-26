"""Publish the pinned knowledge release through the tool catalog."""
from ai_cad.backends.knowledge.rules import Rule, Scope, compile_lookup
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding


def knowledge(scope: Scope, records: tuple[Rule, ...]) -> Binding:
    edition, topics, lookup = compile_lookup(scope, records)
    return Binding(Tool("knowledge.lookup", "knowledge", "按主题检索工程依据。可查主题 " + ", ".join(topics),
                        inputs=("topic:str",), outputs=("decision", "selected", "sources", "conflicts"),
                        requires=("固定项目、阶段和版本",), checks=("出处", "适用范围", "替代关系"),
                        failures=("missing", "conflict", "expected_topic_only"), version=edition,
                        effect="只读", recovery="适用范围或依据版本变化后重新查询"), lookup)
