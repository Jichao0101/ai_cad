"""P0.1 reproducible intake. Full observations stay in the private evaluation area."""
import argparse
from hashlib import file_digest
import json
import re
from pathlib import Path
import shutil
import stat

from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.inventory import inspect_copy


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def prepare(source, target):
    source, target = source.resolve(), target.resolve()
    if source == target or source in target.parents:
        raise ValueError("Use an isolated location outside the source directory")
    files = sorted(p for p in source.glob("*.CATPart") if p.is_file())
    if not files:
        raise ValueError("No CATParts found")
    target.mkdir(parents=True, exist_ok=False)
    manifest = []
    for index, path in enumerate(files, 1):
        copy = target / f"case-{index:02}.CATPart"
        before = digest(path)
        shutil.copyfile(path, copy)
        copy.chmod(stat.S_IREAD)
        if before != digest(copy) or before != digest(path):
            raise RuntimeError("Input changed during snapshot")
        manifest.append(dict(source=str(path), copy=copy.name, sha256=before, bytes=path.stat().st_size))
    write(target / "manifest.json", manifest)


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def verified_copy(target, item):
    name = item["copy"]
    path = target / name
    if (not re.fullmatch(r"case-[0-9]{2,}\.CATPart", name)
            or path.resolve().parent != target.resolve() or path.is_symlink()
            or path.samefile(item["source"]) or path.stat().st_mode & stat.S_IWRITE
            or digest(path) != item["sha256"] or digest(Path(item["source"])) != item["sha256"]):
        raise ValueError("Invalid or changed evaluation snapshot")
    return path


def inspect(target, pid, exe):
    for item in json.loads((target / "manifest.json").read_text(encoding="utf-8")):
        copy = verified_copy(target, item)
        report = copy.with_suffix(".json")
        if report.exists():
            existing = json.loads(report.read_text(encoding="utf-8"))
            if (existing.get("status") == "observed" and existing.get("sha256") == item["sha256"]
                    and all(existing.get(k) is True for k in ("original_unchanged", "copy_unchanged", "read_only"))):
                continue
            raise RuntimeError(f"Review prior attempt before continuing: {report}")
        app = connect(pid, exe)
        state = dict(pid=pid, sha256=item["sha256"], status="opening")
        write(report, state)
        print("opening", copy.name, flush=True)
        try:
            state.update(inspect_copy(app, copy))
            state.update(status="observed")
        except Exception as e:
            state.update(status="unresolved", error=str(e))
            raise
        finally:
            state["original_unchanged"] = digest(Path(item["source"])) == item["sha256"]
            state["copy_unchanged"] = digest(copy) == item["sha256"]
            write(report, state)
        if not all((state["original_unchanged"], state["copy_unchanged"])):
            raise RuntimeError("Source or copy changed")
        print("observed", copy.name, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--source", type=Path)
    action.add_argument("--pid", type=int)
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    if args.source:
        prepare(args.source, args.target)
    elif args.exe and args.exe.is_absolute():
        inspect(args.target.resolve(), args.pid, args.exe.resolve())
    else:
        parser.error("Specify the bound host with --pid and --exe")
