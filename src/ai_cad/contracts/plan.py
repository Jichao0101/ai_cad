"""An action refers to a published tool, never a node, script or callable."""
from typing import TypedDict


class Action(TypedDict):
    tool: str
    args: dict


def parse_action(proposal: dict) -> Action:
    if (set(proposal) != {"tool", "args"} or not isinstance(proposal["args"], dict)
            or not isinstance(proposal["tool"], str) or not proposal["tool"].strip()
            or proposal["tool"].startswith("model.") or "input_version" in proposal["args"]):
        raise ValueError("Invalid action proposal")
    return Action(tool=proposal["tool"], args=proposal["args"])
