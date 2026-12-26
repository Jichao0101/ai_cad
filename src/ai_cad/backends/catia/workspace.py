"""Immutable input and one fresh CATPart per admitted operation. No implicit replay."""
from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import stat

from ai_cad.core.journal import canonical, fingerprint
from ai_cad.operators.geometry.seam import SeamRule
from ai_cad.operators.geometry.zone import ZoneRule
from .inventory import objects, open_readonly
from .reader import Source, digest, _serial
from .session import connect


def clone(source, target, version):
    if (target.suffix.lower() != ".catpart" or source.resolve(strict=True) != source
            or target.resolve() != target or digest(source) != version):
        raise ValueError("Invalid copy request")
    with source.open("rb") as inp, target.open("xb") as out:
        shutil.copyfileobj(inp, out)
    if digest(target) != version:
        raise RuntimeError("Copy differs from input")


@contextmanager
def edit_copy(source, path, expected):
    """Only open a fresh private copy. Leave unexpected changes isolated for reconciliation."""
    if path == source.copy or path.resolve(strict=True) != path or digest(path) != expected:
        raise ValueError("Unverified candidate")
    app = connect(source.pid, source.exe)
    if path.name in {d.Name for d in objects(app.Documents)}:
        raise RuntimeError("Candidate is already open")
    doc = app.Documents.Open(str(path))

    def verify():
        source.verify()
        current = connect(source.pid, source.exe)
        if (Path(doc.FullName).resolve() != path or Path(current.ActiveDocument.FullName).resolve() != path
                or doc.ReadOnly or path.resolve(strict=True) != path or digest(path) != expected):
            raise RuntimeError("Candidate or host binding changed")

    verify()
    try:
        yield doc, verify
        verify()
        doc.Save()
        if not doc.Saved or Path(doc.FullName).resolve() != path:
            raise RuntimeError("Unverified save")
    finally:
        if doc.Saved and Path(doc.FullName).resolve() == path:
            doc.Close()
    path.chmod(stat.S_IREAD)
    source.verify()


@dataclass(frozen=True)
class Workspace:
    source: Source
    root: Path
    protected: tuple[str, ...]
    seam: SeamRule | ZoneRule | None = None

    def __post_init__(self):
        roles = {r.role for r in self.source.roles}
        if isinstance(self.seam, ZoneRule) and (roles != set(self.protected)
                or any(not set(group) <= roles for _, group in self.seam.zones)):
            raise ValueError("Regional fills must protect all source roles")
        if self.seam and (self.seam.region in roles or not set(self.seam.supports) <= set(self.protected)):
            raise ValueError("Seam references must be protected, distinct from the candidate")
        if (self.root.resolve(strict=True) != self.root or not self.root.is_dir()
                or not set(self.protected) <= roles or self.root == self.source.copy.parent):
            raise ValueError("Expected a separate trial root and known protection roles")

    def paths(self, key):
        if not re.fullmatch("[a-f0-9]{64}", key) or self.root.resolve(strict=True) != self.root:
            raise ValueError("Invalid artifact identity")
        path = self.root / (key + ".CATPart")
        proof = path.with_suffix(".json")
        if path.resolve() != path or proof.resolve() != proof:
            raise ValueError("Artifact path changed")
        return path, proof

    def lookup(self, key):
        path, proof = self.paths(key)
        entry = json.loads(proof.read_text(encoding="utf8"))
        result = entry["receipt"]
        command = entry["command"]
        if (fingerprint(command) != key or result["artifact"] != key
                or any(result[k] != command[k] for k in ("operation_id", "document", "session"))
                or command["document"] != self.source.document or command["session"] != str(self.source.pid)
                or command["args"]["input_version"] != self.source.version
                or result["status"] not in ("trial_ready", "check_failed")
                or result["readback"]["passed"] is not (result["status"] == "trial_ready")
                or result["input_version"] != self.source.version
                or not path.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
                or digest(path) != result["version"]):
            raise RuntimeError("Stale artifact")
        return path, result

    def _baseline(self, command):
        self.source.verify()
        if (command["document"] != self.source.document or command["session"] != str(self.source.pid)
                or command["args"]["input_version"] != self.source.version):
            raise PermissionError("Wrong candidate binding")
        parent = command["args"].get("parent")
        if parent is None:
            return self.source.copy, self.source.version
        base, previous = self.lookup(parent)
        if (previous["status"] != "trial_ready" or previous["operation_id"].split(":")[0]
                != command["operation_id"].split(":")[0]):
            raise PermissionError("Unrelated upstream artifact")
        return base, previous["version"]

    def apply(self, command, *, build, inspect):
        key = fingerprint(command)
        path, proof = self.paths(key)
        saved_record = path.with_suffix(".saved.json")
        with _serial:
            base, version = self._baseline(command)
            if proof.exists() or path.exists() or saved_record.exists():
                raise RuntimeError("Existing candidate must be reconciled")
            clone(base, path, version)
            with edit_copy(self.source, path, version) as (doc, guard):
                initial = build(doc, command, guard)
            # Only a closed, read-only, versioned candidate can resume at readback.
            record = {"command": command, "parent_version": version, "version": digest(path),
                      "before_save": initial}
            with saved_record.open("x", encoding="utf8") as stream:
                stream.write(canonical(record))
            return self._readback(command, inspect)

    def _readback(self, command, inspect):
        key = fingerprint(command)
        path, proof = self.paths(key)
        record = path.with_suffix(".saved.json")
        if record.resolve(strict=True) != record or proof.exists():
            raise RuntimeError("Missing or conflicting save evidence")
        saved = json.loads(record.read_text(encoding="utf8"))
        base, version = self._baseline(command)
        if (fingerprint(saved["command"]) != key or saved["parent_version"] != version
                or not path.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
                or saved["version"] == version or digest(path) != saved["version"]):
            raise RuntimeError("Unverified saved candidate")
        initial = saved["before_save"]
        with open_readonly(connect(self.source.pid, self.source.exe), path) as doc:
            measurement = inspect(doc, command, initial)
        self.source.verify()
        if (digest(path) != saved["version"] or digest(base) != version
                or not path.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY):
            raise RuntimeError("Candidate changed during verification")
        result = {k: command[k] for k in ("session", "document", "operation_id")}
        result.update(status="trial_ready" if measurement["passed"] else "check_failed",
                      artifact=key, version=saved["version"], parent_version=version,
                      input_version=self.source.version, before_save=initial, readback=measurement)
        if not measurement["passed"] and measurement.get("seam", {}).get("passed") is False:
            result["reason"] = measurement["seam"]["reason"]
        with proof.open("x", encoding="utf8") as stream:
            stream.write(canonical({"command": command, "receipt": result}))
        return result

    def reconcile(self, command, *, inspect=None):
        """Use an existing receipt or resume readback only. Never retry an uncertain write."""
        try:
            with _serial:
                self.source.verify()
                key = fingerprint(command)
                _, proof = self.paths(key)
                if inspect is not None and not proof.exists():
                    return self._readback(command, inspect)
                _, result = self.lookup(key)
                return result
        except (KeyError, IndexError, TypeError, OSError, RuntimeError, ValueError):
            return {"status": "unknown", "operation_id": command["operation_id"]}
