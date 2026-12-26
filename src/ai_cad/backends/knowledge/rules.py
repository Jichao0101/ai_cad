"""Search an explicitly supplied, reviewed release. No filesystem access or cross-project fallback."""
from dataclasses import asdict, dataclass
from graphlib import TopologicalSorter

from ai_cad.contracts import Tool
from ai_cad.core.executor import Binding
from ai_cad.core.journal import fingerprint


PRIORITY = ("clarification", "signed_sor", "knowledge_tree")
REFERENCE = ("part", "video", "example", "pending")


@dataclass(frozen=True)
class Scope:
    project: str
    stage: str
    revision: str

    def __post_init__(self):
        if not all(type(v) is str and v.strip() for v in (self.project, self.stage, self.revision)):
            raise ValueError("Incomplete knowledge scope")


@dataclass(frozen=True)
class Rule:
    key: str
    topic: str
    scope: Scope
    kind: str
    source: str
    version: str
    quote: str
    conclusion: str
    replaces: tuple[str, ...] = ()

    def __post_init__(self):
        if self.kind not in PRIORITY + REFERENCE or not isinstance(self.scope, Scope):
            raise ValueError("Invalid provenance")
        if not all(type(v) is str and v.strip() for v in
                   (self.key, self.topic, self.source, self.version, self.quote, self.conclusion)):
            raise ValueError("Incomplete source or interpretation")
        if self.replaces and self.kind != "clarification":
            raise ValueError("Only confirmed clarifications can supersede earlier decisions")


def knowledge(scope: Scope, records: tuple[Rule, ...]) -> Binding:
    """Bind a single applicability scope at assembly. The model can only choose a topic."""
    rows = sorted((r for r in records if r.scope == scope), key=lambda r: r.key)
    index = {r.key: r for r in rows}
    if len(index) != len(rows):
        raise ValueError("Duplicate rule identity")
    retired = set()
    for row in rows:
        for key in row.replaces:
            old = index.get(key)
            if not old or old.kind != "clarification" or old.topic != row.topic:
                raise ValueError("Invalid replacement target")
            retired.add(key)
    TopologicalSorter({r.key: r.replaces for r in rows}).prepare()
    edition = fingerprint({"scope": asdict(scope), "rules": [asdict(r) for r in rows]})

    def lookup(args):
        if (set(args) != {"topic", "input_version"} or type(args["topic"]) is not str
                or not args["topic"].strip()):
            return {"status": "unavailable", "reason": "expected_topic_only"}
        matches = [r for r in rows if r.topic == args["topic"]]
        active = [r for r in matches if r.kind in PRIORITY and r.key not in retired]
        rank = min((PRIORITY.index(r.kind) for r in active), default=None)
        best = [r for r in active if PRIORITY.index(r.kind) == rank]
        values = {r.conclusion for r in best}
        resolved = len(values) == 1
        return {
            "status": "observed", "topic": args["topic"], "scope": asdict(scope), "edition": edition,
            "decision": "resolved" if resolved else ("conflict" if best else "missing"),
            "selected": [r.key for r in best] if resolved else [],
            "conclusion": best[0].conclusion if resolved else None,
            "conflicts": [r.key for r in active if len(values) > 1 or r.conclusion not in values],
            "retired": [r.key for r in matches if r.key in retired],
            "references": [r.key for r in matches if r.kind in REFERENCE],
            "sources": [asdict(r) for r in matches],
        }

    topics = ", ".join(sorted({row.topic for row in rows}))
    return Binding(Tool("knowledge.lookup", "knowledge", "按主题检索工程依据。可查主题 " + topics,
                        inputs=("topic:str",), outputs=("decision", "selected", "sources", "conflicts"),
                        requires=("固定项目、阶段和版本",), checks=("出处", "适用范围", "替代关系"),
                        failures=("missing", "conflict", "expected_topic_only"), version=edition,
                        effect="只读"), lookup)
