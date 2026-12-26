"""Trial authority for one explicitly approved left spoke and its adjoining rim."""
from dataclasses import asdict, dataclass
from functools import partial

from ai_cad.backends.catia import strip
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.domain.steering_wheel.half import HalfScope, infer, observe
from ai_cad.domain.steering_wheel.retention import derive, evaluate, translated, unique_edge


@dataclass(frozen=True)
class Permit:
    scope: HalfScope
    edition: str
    spoke: str
    rim: str
    authority: str
    orientation: int = 1

    def __post_init__(self):
        if (not self.authority.strip() or self.orientation not in (-1, 1) or not self.edition
                or self.scope.exceptions != () or self.spoke == self.rim
                or not {self.spoke, self.rim} <= set(self.scope.candidates)):
            raise ValueError("Missing left branch authority")


@dataclass(frozen=True)
class Policy:
    workspace: object
    permit: Permit

    @property
    def orientation(self):
        return self.permit.orientation

    def rule(self, surfaces, retention):
        scope = self.permit.scope
        result = derive(infer(scope, surfaces), surfaces, retention, scope.tolerance_mm)
        if result["spoke"] != self.permit.spoke or result["rim"] != self.permit.rim:
            raise ValueError("Unexpected side or association")
        return dict(result, authority=self.permit.authority, edition=self.permit.edition,
                    orientation=self.orientation)

    def geometry(self, command, before):
        args = command["args"]
        rows = {k: v for k, v in before.items() if k != "parent"}
        if "parent" not in args:
            return self.rule(rows, args["retention"])
        _, previous = self.workspace.lookup(args["parent"])
        rule = previous["readback"]["rule"]
        if self.rule(rows, rule["retained_mm"]) != rule:
            raise ValueError("Changed reference geometry")
        return rule

    @staticmethod
    def plane(rule):
        cut = translated(rule["interface"], rule["normal"], -rule["retained_mm"])
        a, b = cut["start_mm"], cut["end_mm"]
        x, y, z = rule["normal"]
        i, j, k = [b[t]-a[t] for t in range(3)]
        # The last point orients the plane along the signed left normal.
        return a, b, [a[0]+y*k-z*j, a[1]+z*i-x*k, a[2]+x*j-y*i]

    @staticmethod
    def terminal(rule, surface):
        expected = translated(rule["interface"], rule["normal"], -rule["retained_mm"])
        return unique_edge(surface, expected, "free", rule["tolerance_mm"])["id"]

    evaluate = staticmethod(evaluate)

    def validate(self, task, args, history, *, parent, role):
        expected = {"surface", "input_version", "parent" if parent else "retention"}
        if (set(args) != expected or args["input_version"] != task.input_version or args["surface"] != role
                or (parent and not isinstance(args["parent"], str))):
            raise ValueError("Wrong target")
        if parent:
            receipts = [o["result"] for o in history if o["tool"] == parent
                        and o["result"].get("artifact") == args["parent"]]
            if len(receipts) != 1 or receipts[0]["status"] != "trial_ready":
                raise ValueError("Missing verified parent")
            try:
                stored = self.workspace.lookup(args["parent"])[1]
            except (OSError, KeyError, TypeError, RuntimeError) as exc:
                raise ValueError("Unverified upstream result") from exc
            if stored != receipts[0]:
                raise ValueError("Changed receipt")
            return
        context = {"document": task.document, "observations": history}
        current = observe(dict(_context=context, input_version=task.input_version),
                          scope=self.permit.scope, edition=self.permit.edition)
        if (not history or history[-1]["tool"] != "evidence.half" or current.get("decision") != "candidate"
                or fingerprint(current) != fingerprint(history[-1]["result"])):
            raise ValueError("Missing current half-model evidence")
        rows = {o["args"]["surface"]: o["result"] for o in history if o["tool"] == "cad.topology"
                and o["args"]["surface"] in self.permit.scope.roles}
        self.rule(rows, args["retention"])


def strip_trials(workspace, permit):
    if set(workspace.protected) != set(permit.scope.roles) or workspace.seam:
        raise ValueError("Protect the whole input")
    policy = Policy(workspace, permit)
    version = fingerprint(["strip-v2", workspace.source.version, asdict(permit)])
    entries = []
    for op, role, parent, label in (
            ("cad.trim_strip", permit.spoke, "", "从轮圈连接边向内保留指定长度并截断"),
            ("cad.extend_strip", permit.spoke, "cad.trim_strip", "从已核对截断边重构至对称面"),
            ("cad.join_strip", permit.rim, "cad.extend_strip", "连接轮圈并保留镜像端部")):
        tool = Tool(op, "cad", label, writes=True, version=version,
                    inputs=("surface:role", "parent:observed_id" if parent else "retention:mm"),
                    outputs=("artifact:observed_id", "readback"), requires=(permit.authority, role),
                    checks=("保留侧", "端边", "面积", "保护区域", "保存读回"),
                    effect="发泡分支独立副本", recovery="核实候选与上游版本，结果不明时隔离")
        entries.append(Binding(tool, partial(strip.apply, workspace, policy),
                               validate=partial(policy.validate, parent=parent, role=role),
                               query=partial(workspace.reconcile, inspect=partial(
                                   strip.inspect, workspace=workspace, policy=policy)),
                               unavailable=workspace.source.unavailable, roles=(role,), planned_trial=True,
                               parent_tool=parent, report_root=str(workspace.root)))
    return tuple(entries)
