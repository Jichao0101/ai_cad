"""Freeze the evaluation inputs and the implementation actually under test, not its results."""
from importlib.metadata import version
import json
from pathlib import Path
import platform
import stat

from ai_cad.backends.knowledge.rules import Rule, Scope
from ai_cad.bootstrap.knowledge import knowledge
from ai_cad.core.journal import canonical, fingerprint
from ai_cad.operators.geometry.roles import Role
from .inventory import digest
from .partition import Case, Release, approved_inputs, partition


ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills/cad_design/SKILL.md"


def code_identity():
    lock = ROOT / "requirements-win-py313.lock"
    for line in lock.read_text(encoding="utf8").splitlines():
        package, expected = line.split("==")
        if version(package) != expected:
            raise ValueError(f"Dependency drift: {package}")
    files = {p.relative_to(ROOT).as_posix(): digest(p)
             for folder in ("src/ai_cad", "tools/evaluation")
             for p in (ROOT / folder).rglob("*.py")}
    return {"code": fingerprint(files), "skill": digest(SKILL), "runtime": platform.python_version(),
            "dependencies": digest(lock), "graph": files["src/ai_cad/runtime/graph.py"]}


def checked_knowledge(config):
    if set(config) != {"scope", "review_ref", "rules"} or not config["review_ref"].strip():
        raise ValueError("Knowledge needs a separate release review")
    scope = Scope(**config["scope"])
    rows = []
    for item in config["rules"]:
        if item["kind"] not in ("clarification", "signed_sor", "knowledge_tree"):
            raise ValueError("Evaluation only permits released engineering rules")
        row = dict(item)
        for name in ("replaces", "requires", "checks"):
            if not isinstance(row.get(name, []), list):
                raise ValueError("Expected rule references")
            row[name] = tuple(row.get(name, []))
        rows.append(Rule(scope=scope, **row))
    if not rows:
        raise ValueError("Missing frozen rules")
    return knowledge(scope, tuple(rows))


def bindings_for(items):
    answer = []
    for item in items:
        if set(item) != {"role", "feature", "groups"} or not isinstance(item["groups"], list):
            raise ValueError("Only role, feature and group names are released")
        answer.append(Role(item["role"], item["feature"], tuple(item["groups"])))
    if len(answer) < 2 or len({x.role for x in answer}) != len(answer):
        raise ValueError("Distinct support roles required")
    if len({(x.groups, x.feature) for x in answer}) != len(answer):
        raise ValueError("Duplicate support binding")
    return tuple(answer)


def load_dataset(folder):
    """All identity, provenance and review records remain on the evaluator side."""
    folder = folder.resolve(strict=True)
    spec = json.loads((folder / "release.json").read_text(encoding="utf8"))
    if set(spec) - {"zones"} != {"cases", "releases", "roles", "knowledge", "model"}:
        raise ValueError("Invalid release fields")
    cases = [Case(**row) for row in spec["cases"]]
    indexed = partition(cases)
    releases = [Release(**row) for row in spec["releases"]]
    if not cases or not releases or set(spec["roles"]) != {i.case_id for i in releases}:
        raise ValueError("No released tasks or unbound roles")
    if {c.case_id for c in cases if c.source != "finished_only"} != set(spec["roles"]):
        raise ValueError("Incomplete case release")
    if (len({i.project.casefold() for i in cases}) != len({i.project for i in cases})
            or any(i.project != i.project.strip() or i.case_id != i.case_id.strip() for i in cases)):
        raise ValueError("Ambiguous manifest identifiers")
    staging, answers = folder / "inputs", folder / "answers"
    if any(p.resolve(strict=True) != p for p in (staging, answers, folder / "release.json")):
        raise ValueError("Unexpected data redirection")
    inputs = {}
    for group in ("development", "holdout"):
        paths = approved_inputs(cases, releases, staging, answers, group)
        members = [row for row in releases if indexed[row.case_id].partition == group]
        for row, path in zip(members, paths, strict=True):
            if path.stat().st_mode & stat.S_IWRITE:
                raise ValueError("A release must be read-only")
            inputs[row.case_id] = (path, row.input_hash, bindings_for(spec["roles"][row.case_id]))
    if not any(indexed[i].partition == "development" for i in inputs):
        raise ValueError("Development release required before holdout")
    zones = spec.get("zones", {})
    if not isinstance(zones, dict) or not zones.keys() <= inputs.keys():
        raise ValueError("Unknown case scope")
    for key, scopes in zones.items():
        allowed = {role.role for role in inputs[key][2]}
        if not isinstance(scopes, dict) or not scopes:
            raise ValueError("Missing regional topics")
        for topic, roles in scopes.items():
            if (not topic.startswith("boundary.") or not topic[9:].isidentifier()
                    or not isinstance(roles, list) or len(roles) < 2 or len(set(roles)) != len(roles)
                    or not set(roles) <= allowed):
                raise ValueError("Invalid regional topic or support")
    originals = {digest(p) for p in answers.rglob("*") if p.is_file() and p.suffix.lower() == ".catpart"}
    if not {c.original_hash for c in cases} <= originals:
        raise ValueError("Missing evaluator-side references")
    return spec, indexed, inputs


def check_retrieval(binding, history, version):
    """Reconstruct each lookup from the pinned release, including indirect tool evidence."""
    seen, trace = [], []
    for observation in history:
        result = observation["result"]
        if observation["tool"] == "knowledge.lookup":
            expected = binding.implementation({**observation["args"], "input_version": version})
            actual = {k: v for k, v in result.items() if k != "planning_issue"}
            if canonical(expected) != canonical(actual):
                raise ValueError("Retrieval differs from the frozen knowledge release")
            if result["status"] == "observed":
                seen.append(actual)
            trace.append({"topic": result.get("topic"), "decision": result.get("decision", "unavailable"),
                          "edition": result.get("edition"),
                          "records": [r["key"] for r in result.get("sources", [])]})
        elif "knowledge" in result:
            if not any(canonical(result["knowledge"]) == canonical(row) for row in seen):
                raise ValueError("Unknown knowledge reference")
    return trace


def exclusive(path, value):
    with path.open("x", encoding="utf8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False, sort_keys=True)


def snapshot(spec, codes, catalogs):
    return {"format": 1, "implementation": codes, "dataset": fingerprint(spec),
            "knowledge": checked_knowledge(spec["knowledge"]).tool.version,
            "catalogs": catalogs, "model_configuration": fingerprint(spec["model"])}
