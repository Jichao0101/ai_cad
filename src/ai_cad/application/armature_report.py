"""Immutable engineering review alongside the stage model and technical receipt."""
from hashlib import sha256
import json
from pathlib import Path

from ai_cad.application.engineering_report import render_html
from ai_cad.application.report_files import exports
from ai_cad.workflow.nodes.steering_wheel.catia.checks import engineering_report


def publish(root, state, view):
    revision = len(state["executions"])
    stem = f"engineering-{revision:03}-{view['run_id']}-{view['outcome']}"
    report = engineering_report(dict(state,run_id=state["task_id"],revision=revision,status=view["outcome"]))
    report.update(stage_id=view["run_id"],technical_report_id=view.get("report_id"),
                  scope="知识树登记的八类工程检查，完整 DS 尚未评估。")
    report["review"]["changes"] = state["events"]
    report["review"]["inputs"] = state["design_files"]
    report["review"]["binding"] = state["design_bindings"]
    report["review"]["goal"] = state["goal"]
    report["review"]["failure"] = state.get("failed")
    evidence = stem+".json"
    files = exports(report,evidence,stem)
    files[evidence] = json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False).encode()
    files[stem+".html"] = render_html(report,evidence,tuple(files)).encode()
    hashes = {}
    for name, content in files.items():
        path = Path(root)/name
        with path.open("xb") as stream:
            stream.write(content)
        hashes[name] = sha256(content).hexdigest()
    return Path(root)/(stem+".html"), hashes


def verify(root, hashes):
    for key, version in hashes.items():
        path = Path(root)/key
        if path.resolve() != path or sha256(path.read_bytes()).hexdigest()!=version:
            raise ValueError("工程报告发生变化，请核查报告与对应组件。")
