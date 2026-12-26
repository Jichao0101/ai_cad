"""Combine a measured edge with scoped knowledge and current checks. No CAD dispatch."""


def boundary_evidence(args):
    if (set(args) != {"topic", "surface", "edge", "input_version", "_context"}
            or not all(type(args[k]) is str and args[k].strip() for k in ("edge", "surface", "topic"))):
        return {"status": "unavailable", "reason": "invalid_evidence_request"}
    context = args["_context"]
    tools = {t["contract"]["name"]: t for t in context["capabilities"]}
    history = context["observations"]

    def latest(name, field, value):
        for entry in reversed(history):
            if name == "cad.topology" and tools.get(entry["tool"], {}).get("contract", {}).get("writes"):
                return None
            if entry["tool"] != name:
                continue
            result = entry["result"]
            if result.get("status") != "observed":
                return None
            if result.get(field) == value:
                return result
        return None

    rules = latest("knowledge.lookup", "topic", args["topic"])
    surface = latest("cad.topology", "roles", [args["surface"]])
    missing = []
    if not rules or rules.get("edition") != tools.get("knowledge.lookup", {}).get("contract", {}).get("version"):
        missing.append("current_knowledge")
    if (not surface or surface.get("version") != args["input_version"]
            or surface.get("document") != context["document"] or len(surface.get("bindings", [])) != 1):
        missing.append("current_surface")
    if missing:
        return {"status": "unavailable", "reason": "missing_observations", "missing": missing}
    edges = [e for e in surface["edges"] if e["id"] == args["edge"]]
    if len(edges) != 1 or edges[0]["kind"] != "free":
        return {"status": "unavailable", "reason": "unverified_free_edge"}
    edge = edges[0]
    selected = [s for s in rules["sources"] if s["key"] in rules["selected"]]
    if rules["decision"] != "resolved" or not selected:
        missing.append("resolve_conflict" if rules["decision"] == "conflict" else "applicable_rule")
    # Required engineering facts remain unresolved until an explicit observation supports them.
    required = {key for s in selected for key in s["requires"]}
    if len(edge["faces"]) == 1 and edge["faces"][0] in {f["id"] for f in surface["faces"]}:
        required.discard("support_face")
    missing.extend(sorted(required))
    checks = []
    for name in sorted({"cad.topology", *(name for s in selected for name in s["checks"])}):
        tool = tools.get(name)
        if not tool or tool["contract"]["writes"]:
            checks.append({"name": name, "available": False, "reason": "no_visible_read_check"})
        else:
            checks.append({"name": name, "available": tool["available"], "reason": tool["reason"],
                           "version": tool["contract"]["version"], "measured_at": tool["measured_at"]})
        if not checks[-1]["available"]:
            missing.append("check:" + name)
    return {
        "status": "observed", "document": surface["document"], "version": surface["version"],
        "surface": surface["bindings"][0]["ref"], "edge": edge, "frame": surface["frame"],
        "knowledge": rules, "checks": checks, "missing": missing,
        "assessment": "needs_evidence" if missing else "ready_for_review",
    }
