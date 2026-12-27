"""Dispatch authorized operations, accounting for every trial effect."""
from dataclasses import asdict
import json
from time import time

from ai_cad.contracts.tool import BudgetExhausted
from ai_cad.contracts import RequestRejected, State, Task
from ai_cad.contracts.plan import parse_action
from ai_cad.contracts.parameter import UNITS
from ai_cad.workflow.dynamic.parameters import parameter_view, verify_numeric
from ai_cad.core.catalog import Catalog
from ai_cad.workflow.dynamic.execute import begin
from ai_cad.workflow.dynamic.validate import compile_steps, fields
from ai_cad.core.journal import Journal


def data(value):
    if not isinstance(value, dict):
        raise TypeError("Expected a dictionary")
    return json.loads(json.dumps(value, allow_nan=False))


class Executor:
    def __init__(self, catalog: Catalog, task: Task, *,
                 run: str = "", journal: Journal | None = None):
        self._catalog = catalog
        self._task = task
        self._run = run
        self._journal = journal

    def _within_deadline(self):
        if self._task.deadline_unix is not None and time() >= self._task.deadline_unix:
            raise BudgetExhausted("deadline")

    def prepare(self, proposal, state):
        workflow = ""
        if set(proposal) == {"plan"}:
            steps = proposal["plan"]
        else:
            action = parse_action(proposal)
            binding = self._catalog.entries.get(action["tool"])
            if binding and binding.tool.kind != "workflow" and (
                    UNITS.intersection(fields(binding.tool.inputs).values())):
                outputs = fields(binding.tool.outputs)
                if not outputs:
                    raise RequestRejected("missing_output_contract")
                steps = [dict(action, id="single", expect=next(iter(outputs)))]
                return begin(compile_steps(steps, self._catalog, self._task, state["remaining"]), "")
            if not binding or binding.tool.kind != "workflow":
                return {"action": action, "queue": [], "step": {}, "results": {}, "workflow": ""}
            workflow = binding.tool.name
            if not self._catalog.describe(self._task, workflow)["available"]:
                raise RequestRejected("workflow_unavailable")
            inputs = fields(binding.tool.inputs)
            if set(action["args"]) != set(inputs):
                raise RequestRejected("invalid_workflow_inputs")
            steps = json.loads(binding.recipe)
            consumed = set()
            for row in steps:
                target = fields(self._catalog.entries[row["tool"]].tool.inputs)
                for key, arg in row["args"].items():
                    if type(arg) is dict and set(arg) == {"input"}:
                        slot = arg["input"]
                        kind = inputs.get(slot)
                        if not kind or kind != target.get(key):
                            raise RequestRejected("workflow_unit_or_type_mismatch")
                        value = action["args"][slot]
                        if kind in UNITS:
                            if type(value) is not dict or set(value) != {"parameter"}:
                                raise RequestRejected("invalid_workflow_binding")
                        elif type(value) is not str:
                            raise RequestRejected("invalid_workflow_binding")
                        row["args"][key] = value
                        consumed.add(slot)
            if consumed != set(inputs):
                raise RequestRejected("unused_workflow_inputs")
        admitted = compile_steps(steps, self._catalog, self._task, state["remaining"])
        return begin(admitted, workflow)

    def __call__(self, name: str, payload: dict, *, state: State | None = None) -> dict:
        binding = self._catalog.entries.get(name)
        if not binding or name not in self._task.permitted or binding.tool.kind == "workflow":
            raise RequestRejected(f"Unavailable capability: {name}")
        args = data(payload)
        if args.get("input_version") != self._task.input_version:
            raise ValueError("Stale input")
        verify_numeric(self._task, binding, args, state, self._run)
        if binding.tool.writes and (not self._journal or not self._run or not state):
            raise PermissionError("Missing controller admission")

        def validate():
            if binding.validate:
                history = data({"items": state["observations"]})["items"] if state else []
                history = history[state.get("revision_start", 0):] if state else []
                try:
                    binding.validate(self._task, data(args), history)
                except (TypeError, ValueError, PermissionError) as exc:
                    raise RequestRejected("invalid_binding") from exc

        if not binding.tool.writes:
            self._within_deadline()
            validate()
            reason = binding.limitation(self._task)
            if reason:
                return {"status": "unavailable", "reason": reason}
            if binding.contextual:
                if (not state or not self._run or state["run_id"] != self._run
                        or state["input_version"] != self._task.input_version or "_context" in args):
                    raise RequestRejected("invalid_evidence_context")
                args["_context"] = {"document": self._task.document,
                                    "observations": state["observations"],
                                    "capabilities": self._catalog.visible(self._task)}
            if name == "model.decide":
                args["capabilities"] = self._catalog.visible(self._task)
                if self._task.study:
                    args["study"] = asdict(self._task.study)
                if self._task.parameters:
                    args["parameters"] = parameter_view(self._task)
                    # Keep full measurement records and approval identities in the local report.
                    for observation in args["observations"]:
                        observation.get("step", {}).pop("parameters", None)
            self._within_deadline()
            result = data(binding.implementation(data(args)))
            if name != "model.decide" and result.get("status") == "trial_ready":
                raise RequestRejected("unexpected_trial_receipt")
            if binding.tool.proceed_when and result.get("status") == "observed":
                field, expected = binding.tool.proceed_when
                if type(result.get(field)) is not str or not result[field].strip():
                    raise RequestRejected("missing_continuation_field")
                if result[field] != expected:
                    result["planning_issue"] = {"field": field, "actual": result[field], "expected": expected}
            return result
        if (not self._journal or not self._run or not state or state["run_id"] != self._run
                or not binding.validate or not binding.query or binding.tool.backend != "cad"):
            raise PermissionError("Write outside a managed trial")
        index = self._task.budget - state["remaining"]
        if not 1 <= index <= self._task.budget:
            raise PermissionError("Invalid action number")
        key = f"{self._run}:{index}"
        command = {"operation_id": key, "tool": name, "args": args,
                   "session": self._task.session, "document": self._task.document}
        # A recorded command may already have changed the document. Compare its
        # exact request in claim(), then reconcile without repeating preconditions.
        if not self._journal.recorded(self._run, key):
            self._within_deadline()
            reason = binding.limitation(self._task)
            if reason:
                return {"status": "unavailable", "reason": reason}
            if binding.trial_preview:
                current = state["observations"][state.get("revision_start", 0):]
                last = current[-1] if current else {}
                result = last.get("result",{})
                if (last.get("tool")!=binding.trial_preview or result.get("status")!="observed"
                        or not result.get("preview") or result["preview"]!=args.get("preview")
                        or result.get("version_scope")!=self._task.input_version
                        or any(o["tool"]==name and o["args"].get("preview")==args["preview"] for o in current)):
                    raise RequestRejected("stale_or_repeated_preview")
            if binding.parent_tool:
                current = state["observations"][state.get("revision_start", 0):]
                parent = next((o for o in reversed(current)
                               if o["result"].get("status") == "trial_ready"), None)
                if (not parent or parent["tool"] != binding.parent_tool
                        or parent["result"].get("artifact") != args.get("parent")):
                    raise RequestRejected("invalid_binding")
                _, recorded = self._journal.effect(self._run, parent["result"]["operation_id"])
                if recorded != parent["result"]:
                    raise RequestRejected("invalid_binding")
            validate()
            if self._task.study and not self._task.study.accepts(name, args, state["observations"]):
                raise RequestRejected("comparison_scope_changed")
            if binding.planned_trial:
                values = {k: v for k, v in args.items() if k != "input_version"}
                for prior in state["observations"][:state.get("revision_start", 0)]:
                    old = prior["result"].get("artifact")
                    if old and values.get("parent") == old:
                        raise RequestRejected("rejected_parent")
                for prior in state["observations"]:
                    if (prior["tool"] == name and prior.get("failed_attempt") and prior["args"] == values):
                        raise BudgetExhausted("repeat_failed_trial")
            self._within_deadline()
        first, reply = self._journal.claim(self._run, self._task, key, command)
        if reply is not None:
            return reply
        # Exceptions leave a pending claim. Re-entry may query but must never write twice.
        reply = data((binding.implementation if first else binding.query)(data(command)))
        if (reply.get("operation_id") != key or reply.get("document") != self._task.document
                or reply.get("session") != self._task.session
                or reply.get("status") not in ("trial_ready", "check_failed")):
            return {"status": "unknown", "operation_id": key}
        self._journal.complete(self._run, key, reply)
        return reply
