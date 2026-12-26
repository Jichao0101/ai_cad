"""Analytical multizone development fixture. References stay with the evaluator."""
from argparse import ArgumentParser
import json
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.reader import Source, digest
from ai_cad.operators.geometry.roles import Role
from .frame_release import control_release
from .frozen import exclusive
from .project import freeze, run_project
from .regions import compare
from .sheet import create_sheet


SIDES = ("West", "East", "South", "North")


def prepare(root, pid, exe):
    frame = create_sheet(pid, exe, root / "inputs", zones=True)
    ref = create_sheet(pid, exe, root / "answers", zones=True, filled=True)
    spec = control_release(digest(frame), digest(ref))
    spec["cases"][0].update(project="zoned", family="generated-frame")
    spec["releases"][0].update(relative_file=frame.name, review_ref="Independent synthetic strips without center patches")
    names = [p+side for p in "ABC" for side in SIDES] + ["D"]
    spec["roles"]["frame"] = [{"feature": name, "groups": ["SheetGeometry"], "role": name.lower()}
                              for name in names]
    spec["zones"] = {"frame": {"boundary."+p: [(p+side).lower() for side in SIDES] for p in "ABC"}}
    rules = spec["knowledge"]["rules"]
    base = rules.pop()
    for p, conclusion, quote in (("A", "continuous_skin_required", "区域 A 要求连续表面。"),
                                 ("B", "preserve_openings", "区域 B 的开口必须保留。"),
                                 ("C", "inspect_before_repair", "区域 C 仅授权观察，未指定用途。")):
        rules.append(dict(base, key=p, topic="boundary."+p, conclusion=conclusion, quote=quote))
    exclusive(root / "release.json", spec)
    return freeze(root)


def annotate(root, pid, exe):
    # Independent fixture coordinates. No predicted edge selections are used to build labels.
    spec = json.loads((root / "release.json").read_text(encoding="utf8"))
    entry, = spec["releases"]
    path = root / "inputs" / entry["relative_file"]
    source = Source(pid, exe, "surface", path, entry["input_hash"],
                    tuple(Role(r["role"], r["feature"], tuple(r["groups"])) for r in spec["roles"]["frame"]))
    labels = []
    for prefix, x, label in (("A", 0., "defect"), ("B", 60., "intentional"), ("C", 120., "insufficient")):
        keys = []
        for side, (u, v) in zip(SIDES, ((x, 10.), (x+40., 10.), (x+20., 0.), (x+20., 20.)), strict=True):
            data = source.read("topology", {"surface": (prefix+side).lower(), "input_version": source.version})
            edge, = [e for e in data["edges"] if e["middle_mm"] == [u, v, 0.]]
            keys.append(edge["id"])
        labels.append({"id": prefix, "label": label, "editable": prefix == "A", "edges": keys})
    labels.append({"id": "D", "label": "healthy", "edges": [], "editable": False})
    return {"case": "frame", "input_version": source.version, "regions": labels,
            "review_ref": "generated fixture interior edge midpoints, original intact D strip"}


def exercise(root, pid, exe):
    print("root", root, flush=True)
    pin = prepare(root, pid, exe)
    print("pin", pin, flush=True)
    common = {"project": "zoned", "pin": pin}
    labels = dict(common, cases=[annotate(root, pid, exe)])
    exclusive(root / "answers/labels.json", labels)
    summary = run_project(root, pin, "zoned", pid, exe)
    case, = summary["cases"]
    reference, = labels["cases"]
    audit = dict(common, cases=[{"case": "frame", "run": case["run"], "input_version": reference["input_version"],
                                 "checked": list("ABCD"), "changed": [],
                                 "evidence": "Input verified before and after read-only observation"}])
    result = compare(summary, labels, audit)
    exclusive(root / "answers/changes.json", audit)
    exclusive(root / "answers/regions.json", result)
    rows = result["cases"][0]
    print(result["counts"], rows["status"], flush=True)
    if (not summary["observation_complete"] or rows["status"] != "pending"
            or [r["detection"] for r in rows["regions"]] != ["hit", "preserved", "review", "no_alarm"]
            or [r["needs_review"] for r in rows["regions"]] != [False, False, True, False]):
        raise ValueError("Inspect individual zones")


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    exercise(Path("runs/p5-evaluation").resolve() / uuid4().hex, args.pid, args.exe)
