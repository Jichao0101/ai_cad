"""Read missing intake fields only. A partial reference scan never certifies release."""
from argparse import ArgumentParser
import json
from pathlib import Path

from ai_cad.backends.catia.inventory import supplement
from ai_cad.backends.catia.session import connect
from .inventory import verified_copy, write
from .verify import review


def run(root, pid, exe):
    review(root)
    for item in json.loads((root / "manifest.json").read_text(encoding="utf-8")):
        copy = verified_copy(root, item)
        report = json.loads(copy.with_suffix(".json").read_text(encoding="utf-8"))
        target = copy.with_suffix(".metadata.json")
        if target.exists():
            raise RuntimeError("Review previous metadata first")
        app = connect(pid, exe)
        state = {"sha256": item["sha256"], "status": "opening", "pid": pid}
        write(target, state)
        state.update(supplement(app, copy, report))
        verified_copy(root, item)
        state.update(status="observed", unchanged=True)
        write(target, state)
        print(copy.stem, "metadata only, unchanged", flush=True)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--pid", type=int, required=True)
    p.add_argument("--exe", type=Path, required=True)
    a = p.parse_args()
    run(a.root.resolve(), a.pid, a.exe)
