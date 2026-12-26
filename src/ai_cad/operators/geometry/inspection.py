"""Read-only disposition of observed openings in one uniformly scoped area."""


def disposition(geometry, history, edition):
    """Use only retrieved requirements. A disposition never grants write permission."""
    lookups = [r["result"] for r in history if r["tool"] == "knowledge.lookup"
               and r["args"].get("topic") == "boundary"]
    rule = lookups[-1] if lookups else {}
    selected = set(rule.get("selected", ()))
    sources = [s for s in rule.get("sources", ()) if s["key"] in selected]
    result = {"decision": "review", "edges": [], "rules": sorted(selected)}
    if not geometry or geometry.get("status") != "observed":
        return dict(result, reason="missing_geometry")
    if (rule.get("edition") != edition or rule.get("decision") != "resolved" or not sources
            or len(sources) != len(selected) or any(s["requires"] or s["checks"] for s in sources)):
        return dict(result, reason="missing_or_conditional_rule")
    if geometry["assessment"] != "candidate" or len(geometry["loops"]) != 1 or geometry["unresolved"]:
        return dict(result, reason="unproven_or_ambiguous_boundary")
    edges = geometry["loops"][0]["edges"]
    conclusion = rule["conclusion"]
    if conclusion == "continuous_skin_required":
        return dict(result, decision="defect", edges=edges, reason="free_loop_in_required_skin")
    if conclusion == "preserve_openings":
        return dict(result, decision="preserve", edges=edges, reason="opening_protected")
    return dict(result, reason="unknown_opening_intent", edges=edges)
