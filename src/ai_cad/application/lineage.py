"""Current design selections across accepted CAD tasks. Historical tasks remain readable."""
import json
from pathlib import Path

from ai_cad.core.journal import Journal, canonical, fingerprint
from ai_cad.domain.steering_wheel.surfaces import SurfaceSet, Surface, SurfaceRole


PARENT = {"repaired": "original", "armature": "repaired", "foam_design": "repaired", "foam": "foam_design"}


class Design:
    def __init__(self, root, document, operations):
        if (not document.strip() or set(operations) != PARENT.keys()
                or any(not isinstance(v, str) or not v.strip() for v in operations.values())):
            raise ValueError("Incomplete design scope")
        self.document = document
        self.operations = dict(operations)
        self.journal = Journal(Path(root))
        with self.journal.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS design_events(
                document TEXT, revision INTEGER, record TEXT NOT NULL, PRIMARY KEY(document,revision))""")

    def _state(self, db):
        surfaces = SurfaceSet(self.document)
        active = {}
        revision = 0
        for seq, raw in db.execute(
                "SELECT revision,record FROM design_events WHERE document=? ORDER BY revision", (self.document,)):
            row = json.loads(raw)
            if seq != revision+1 or row["policy"] != self.operations:
                raise ValueError("Changed lineage or release policy")
            self._apply(surfaces, active, row, seq)
            revision = seq
        return surfaces, active, revision

    @staticmethod
    def _apply(surfaces, active, row, seq):
        role = row["role"]
        parent = active.get(PARENT.get(role))
        if (role in PARENT and (not parent or parent["identity"] != row["parent"])):
            raise ValueError("Stale upstream approval")
        source = None
        if parent:
            source = surfaces.require(SurfaceRole(PARENT[role]), parent["reference"])
        entry = dict(identity=row["identity"], version=row["version"], revision=seq)
        if role in ("armature", "foam"):
            surfaces.accept_product(role, source, fingerprint(row["identity"]))
            changed = {role}
        else:
            surface = Surface(SurfaceRole(role), surfaces.document, row["version"], seq)
            changed = surfaces.publish(surface, source)
            entry["reference"] = surface.ref()
        for key in changed:
            active.pop(key, None)
        active[role] = entry
        return sorted(changed - {role})

    def current(self):
        with self.journal.transaction() as db:
            _, active, revision = self._state(db)
        return dict(revision=revision, active=active, pending=[k for k in PARENT if k not in active])

    def _commit(self, row, expected):
        with self.journal.transaction() as db:
            db.execute("BEGIN IMMEDIATE")
            surfaces, active, revision = self._state(db)
            if expected != revision:
                raise ValueError("Design revision changed")
            row["policy"] = self.operations
            if row["role"] in active and active[row["role"]]["identity"] == row["identity"]:
                return []
            if db.execute("SELECT 1 FROM design_events WHERE document=? AND record=?",
                          (self.document, canonical(row))).fetchone():
                raise ValueError("Superseded selection")
            invalidated = self._apply(surfaces, active, row, revision+1)
            db.execute("INSERT INTO design_events VALUES (?,?,?)",
                       (self.document, revision+1, canonical(row)))
            return invalidated

    def original(self, version, *, expected):
        if not isinstance(version, str) or not version.strip():
            raise ValueError("Missing original version")
        return self._commit(dict(role="original", identity=[version], version=version, parent=None), expected)

    def publish(self, role, approved, *, expected):
        approved.verify(approved.version)
        document, version, parent, operation = approved.controller.provenance(approved.run)
        if document != self.document or role not in PARENT or operation != self.operations[role]:
            raise ValueError("Unexpected product operation")
        if (parent is None) != (PARENT[role] == "original"):
            raise ValueError("Missing or unexpected parent")
        identity = parent.identity() if parent else [version]
        return self._commit(dict(role=role, identity=approved.identity(), version=approved.version,
                                 parent=identity), expected)

    def require(self, role, approved):
        approved.verify(approved.version)
        current = self.current()["active"].get(role)
        if not current or current["identity"] != approved.identity():
            raise ValueError("Approval no longer current")
        return approved
