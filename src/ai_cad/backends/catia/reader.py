"""Constrain V5 observations to an approved local copy and explicit role bindings."""
from dataclasses import asdict, dataclass
from hashlib import file_digest
from pathlib import Path
from stat import FILE_ATTRIBUTE_READONLY
from threading import Lock

from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.roles import Role, resolve

from .geometry import distance, matching_surfaces, signature, topology
from .inventory import open_readonly
from .session import connect


_serial = Lock()


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


@dataclass(frozen=True)
class Source:
    pid: int
    exe: Path
    document: str
    copy: Path
    version: str
    roles: tuple[Role, ...]

    def __post_init__(self):
        if (not self.copy.is_absolute() or self.copy.suffix.lower() != ".catpart"
                or not self.document.strip() or not self.roles or not self.version):
            raise ValueError("Missing document binding")
        if (not isinstance(self.roles, tuple) or not all(isinstance(r, Role) for r in self.roles)
                or len({r.role for r in self.roles}) != len(self.roles)):
            raise ValueError("Missing or ambiguous role binding")

    def verify(self):
        if self.copy.resolve(strict=True) != self.copy:
            raise ValueError("Copy path changed")
        if not self.copy.stat().st_file_attributes & FILE_ATTRIBUTE_READONLY:
            raise ValueError("Copy must be read-only")
        if digest(self.copy) != self.version:
            raise ValueError("Stale document")

    def _candidates(self, doc, role):
        for path, indices, feature in matching_surfaces(doc, role.feature, role.groups):
            identity = fingerprint([self.version, asdict(role), indices, path])
            try:
                evidence = signature(doc, feature)
            except Exception:
                evidence = {"unverified": True}
            row = {"ref": identity, "version": self.version, "groups": list(path),
                   "indices": list(indices), "name": role.feature, **evidence}
            yield row, feature

    def unavailable(self, task):
        if (task.session, task.document, task.input_version) != (str(self.pid), self.document, self.version):
            return "wrong_document_or_session"
        with _serial:
            self.verify()
            connect(self.pid, self.exe)
        return None

    def read(self, operation, args):
        keys = {"topology": ("surface",), "distance": ("first", "second")}[operation]
        if set(args) != {"input_version", *keys} or args["input_version"] != self.version:
            return {"status": "unavailable", "reason": "invalid_request_or_version"}
        bindings = {rule.role: rule for rule in self.roles}
        roles = [args[k] for k in keys]
        if not all(type(r) is str and r in bindings for r in roles):
            return {"status": "unavailable", "reason": "unbound_role"}
        if len(set(roles)) != len(roles):
            return {"status": "unavailable", "reason": "duplicate_target"}
        with _serial:
            self.verify()
            app = connect(self.pid, self.exe)
            try:
                with open_readonly(app, self.copy) as doc:
                    features, selected = [], []
                    for key in roles:
                        rule = bindings[key]
                        candidates = list(self._candidates(doc, rule))
                        decision = resolve(rule, [item for item, _ in candidates])
                        if decision["status"] != "observed":
                            return decision
                        row, feature = next((item, obj) for item, obj in candidates
                                            if item["ref"] == decision["selected"])
                        if any(item["indices"] == row["indices"] for item in selected):
                            return {"status": "unavailable", "reason": "duplicate_target"}
                        selected.append(row)
                        features.append(feature)
                    result = (topology if operation == "topology" else distance)(doc, *features)
            finally:
                self.verify()
        return {"status": "observed", "document": self.document, "version": self.version,
                "roles": roles, "bindings": selected, **result}


def select_source(sources: tuple[Source, ...], role: Role, *, previous=None):
    """Only approved sources are scanned. Return a resolution and the local source, never a COM handle."""
    if not sources or any(role not in source.roles for source in sources):
        raise ValueError("Role not authorized for every candidate source")
    if len({(s.pid, s.exe) for s in sources}) != 1:
        raise ValueError("Cannot combine hosts")
    rows = []
    with _serial:
        for source in sources:
            source.verify()
            try:
                with open_readonly(connect(source.pid, source.exe), source.copy) as doc:
                    rows.extend(row for row, _ in source._candidates(doc, role))
            finally:
                source.verify()
        for source in sources:
            source.verify()
    decision = resolve(role, rows, previous=previous)
    if decision["status"] != "observed":
        return decision, None
    selected = next(row for row in rows if row["ref"] == decision["selected"])
    return decision, next(source for source in sources if source.version == selected["version"])
