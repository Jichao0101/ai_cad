"""Constrain V5 observations to an approved local copy and explicit role bindings."""
from dataclasses import dataclass
from hashlib import file_digest
from pathlib import Path
from stat import FILE_ATTRIBUTE_READONLY
from threading import Lock

from .geometry import distance, locate, topology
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
    roles: tuple[tuple[str, str, str], ...]

    def __post_init__(self):
        if (not self.copy.is_absolute() or self.copy.suffix.lower() != ".catpart"
                or not self.document.strip() or not self.roles or not self.version):
            raise ValueError("Missing document binding")
        if len({r for r, _, _ in self.roles}) != len(self.roles):
            raise ValueError("Ambiguous role")
        if not all(type(s) is str and s.strip() for row in self.roles for s in row):
            raise ValueError("Incomplete role binding")

    def verify(self):
        if self.copy.resolve(strict=True) != self.copy:
            raise ValueError("Copy path changed")
        if not self.copy.stat().st_file_attributes & FILE_ATTRIBUTE_READONLY:
            raise ValueError("Copy must be read-only")
        if digest(self.copy) != self.version:
            raise ValueError("Stale document")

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
        bindings = {role: (group, name) for role, group, name in self.roles}
        roles = [args[k] for k in keys]
        if not all(type(r) is str and r in bindings for r in roles):
            return {"status": "unavailable", "reason": "unbound_role"}
        if len({bindings[r] for r in roles}) != len(roles):
            return {"status": "unavailable", "reason": "duplicate_target"}
        with _serial:
            self.verify()
            app = connect(self.pid, self.exe)
            with open_readonly(app, self.copy) as doc:
                features = [locate(doc, *bindings[r]) for r in roles]
                result = (topology if operation == "topology" else distance)(doc, *features)
            self.verify()
        return {"status": "observed", "document": self.document, "version": self.version,
                "roles": roles, **result}
