"""Exercise file selection, renaming, duplicate names and stale references on independent copies."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
from stat import S_IREAD
from uuid import uuid4

from ai_cad.backends.catia.reader import Source, digest, select_source
from ai_cad.bootstrap.geometry import geometry
from ai_cad.contracts import Task
from ai_cad.core.catalog import Catalog
from ai_cad.core.executor import Executor
from ai_cad.operators.geometry.roles import Role


def verify_pair(first, variant, pid, exe):
    # These bounds come from the analytic fixture only, never from product requirements.
    target = Role("roof", "Roof", area_mm2=(799.999, 800.001),
                  center_mm=((19.999, 20.001), (9.999, 10.001), (8.999, 9.001)))
    loose = Role("any_roof", "Roof")
    floor = Role("floor", "Floor")
    folder = Path("runs/p2-evaluation").resolve() / ("binding-" + uuid4().hex)
    folder.mkdir(parents=True)
    print("evidence", folder.name, flush=True)
    renamed = folder / "renamed.CATPart"
    copyfile(variant, renamed)
    renamed.chmod(S_IREAD)
    sources = tuple(Source(pid, exe, "sheet", path, digest(path), (target, loose, floor))
                    for path in (first, variant, renamed))
    a, b, alias = sources
    if a.version == b.version or alias.version != b.version:
        raise ValueError("Expected two different versions and one renamed copy")
    results = {}

    def observe(label, inputs, spec, previous=None):
        decision, source = select_source(inputs, spec, previous=previous)
        results[label] = decision
        (folder / "bindings.json").write_text(json.dumps(results, allow_nan=False, indent=2), encoding="utf8")
        print(label, decision.get("reason", decision["status"]), len(decision["candidates"]), flush=True)
        return decision, source

    original, chosen = observe("normal", (a, b), target)
    reverse, other = observe("reversed", (b, a), target)
    moved, copied = observe("renamed", (a, alias), target)
    if (original != reverse or original != moved or chosen != b or other != b or copied != alias
            or len(original["candidates"]) != 3):
        raise AssertionError("File order or duplicate name changed binding")
    ambiguous, unresolved = observe("ambiguous", (alias,), loose)
    if unresolved or ambiguous.get("reason") != "ambiguous" or len(ambiguous["candidates"]) != 2:
        raise AssertionError("Expected two different same-name surfaces")
    old, _ = observe("prior", (a,), loose)
    stale, unresolved = observe("new_version", (b,), loose, previous=old["selected"])
    if unresolved or stale.get("reason") != "stale_reference":
        raise AssertionError("Reference incorrectly transferred to new content")

    task = Task("measure", b.version, frozenset({"cad.distance"}), 1, str(pid), b.document)
    execute = Executor(Catalog(geometry(copied)), task)
    args = dict(first="floor", second="roof", input_version=b.version)
    distance = execute("cad.distance", args)
    if (distance.get("status") != "observed" or abs(distance["minimum_mm"] - 9.) > 1e-6
            or distance["bindings"][1]["ref"] != moved["selected"]):
        raise AssertionError("Resolved target changed during measurement")
    failure = execute("cad.distance", dict(args, second="any_roof"))
    if failure.get("reason") != "ambiguous" or "minimum_mm" in failure:
        raise AssertionError("An ambiguous request must not measure")
    for src in sources:
        src.verify()
    results.update(distance=distance, rejected=failure, unchanged=True)
    output = folder / "bindings.json"
    output.write_text(json.dumps(results, allow_nan=False, indent=2), encoding="utf8")
    print("verified", distance["minimum_mm"], "mm", sha256(output.read_bytes()).hexdigest())


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("first", type=Path)
    p.add_argument("variant", type=Path)
    p.add_argument("--pid", type=int, required=True)
    p.add_argument("--exe", type=Path, required=True)
    args = p.parse_args()
    verify_pair(args.first.resolve(), args.variant.resolve(), args.pid, args.exe)
