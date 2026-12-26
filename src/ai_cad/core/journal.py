"""Task records and effect receipts share a local authority, separate from graph checkpoints."""
from contextlib import closing, contextmanager
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from uuid import UUID, uuid4

from ai_cad.contracts import Task
from ai_cad.contracts.parameter import Parameter
from ai_cad.contracts.study import AreaStudy


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def fingerprint(value):
    return sha256(canonical(value).encode()).hexdigest()


def task_spec(task):
    return canonical({**asdict(task), "permitted": sorted(task.permitted)})


class Busy(RuntimeError):
    pass


class Journal:
    def __init__(self, directory: Path):
        self.root = directory.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        with self.transaction() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks(
                id TEXT PRIMARY KEY, spec TEXT NOT NULL, policy TEXT NOT NULL,
                held_session TEXT UNIQUE, created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS stage_plans(
                id TEXT PRIMARY KEY, plan TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS stage_runs(
                plan TEXT, stage TEXT, run TEXT UNIQUE, PRIMARY KEY(plan,stage));
            CREATE TABLE IF NOT EXISTS effects(
                id TEXT PRIMARY KEY, run TEXT NOT NULL, request TEXT NOT NULL, reply TEXT);
            """)

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.root / "journal.sqlite")) as db, db:
            yield db

    @contextmanager
    def driver(self, run):
        if UUID(run).hex != run:
            raise ValueError("Invalid run ID")
        # A crashed process releases this lock. The session and effect records survive.
        with closing(sqlite3.connect(self.root / (run + ".lock.sqlite"), timeout=0)) as guard:
            try:
                guard.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError as exc:
                raise Busy("Task is already advancing") from exc
            yield

    def create(self, task: Task, policy: str, writes: bool, *, stage=None):
        run = uuid4().hex
        spec = task_spec(task)
        try:
            with self.transaction() as db:
                if stage:
                    key = stage["plan"]["key"]
                    spec_plan = canonical(stage["plan"])
                    db.execute("INSERT OR IGNORE INTO stage_plans VALUES(?,?)", (key, spec_plan))
                    if db.execute("SELECT plan FROM stage_plans WHERE id=?", (key,)).fetchone()[0] != spec_plan:
                        raise ValueError("Stage plan changed")
                    if not db.execute("INSERT OR IGNORE INTO stage_runs VALUES(?,?,?)",
                                      (key, stage["stage"], run)).rowcount:
                        raise Busy("Stage already started")
                db.execute("INSERT INTO tasks(id,spec,policy,held_session) VALUES(?,?,?,?)",
                           (run, spec, policy, task.session if writes else None))
        except sqlite3.IntegrityError as exc:
            raise Busy("CAD session is occupied") from exc
        return run

    def read(self, run, policy):
        with self.transaction() as db:
            row = db.execute("SELECT spec,policy FROM tasks WHERE id=?", (run,)).fetchone()
        if not row:
            raise KeyError(run)
        if row[1] != policy:
            raise PermissionError("Policy or capability revision changed")
        spec = json.loads(row[0])
        spec["permitted"] = frozenset(spec["permitted"])
        spec["parameters"] = tuple(Parameter(**p) for p in spec.get("parameters", ()))
        if spec.get("study") is not None:
            spec["study"] = AreaStudy(**spec["study"])
        return Task(**spec)

    def release(self, run):
        with self.transaction() as db:
            db.execute("UPDATE tasks SET held_session=NULL WHERE id=? AND NOT EXISTS "
                       "(SELECT 1 FROM effects WHERE run=? AND reply IS NULL)", (run, run))

    def effect(self, run, key):
        with self.transaction() as db:
            row = db.execute("SELECT request,reply FROM effects WHERE run=? AND id=?", (run, key)).fetchone()
        if not row or not row[1]:
            raise ValueError("Missing verified effect")
        return json.loads(row[0]), json.loads(row[1])

    def recorded(self, run, key):
        with self.transaction() as db:
            return db.execute("SELECT 1 FROM effects WHERE id=? AND run=?", (key, run)).fetchone() is not None

    def claim(self, run, task, key, command):
        """Return (first dispatch, known result). An unresolved claim always requires a query."""
        request = canonical(command)
        with self.transaction() as db:
            db.execute("BEGIN IMMEDIATE")
            owner = db.execute("SELECT held_session,spec FROM tasks WHERE id=?", (run,)).fetchone()
            if owner != (task.session, task_spec(task)):
                raise PermissionError("Lost CAD session lease or changed task")
            row = db.execute("SELECT request,reply FROM effects WHERE id=? AND run=?", (key, run)).fetchone()
            if row:
                if row[0] != request:
                    raise ValueError("Effect identity reused with different arguments")
                return False, json.loads(row[1]) if row[1] else None
            db.execute("INSERT INTO effects(id,run,request) VALUES(?,?,?)", (key, run, request))
            return True, None

    def complete(self, run, key, result):
        with self.transaction() as db:
            n = db.execute("UPDATE effects SET reply=? WHERE id=? AND run=? AND reply IS NULL",
                           (canonical(result), key, run)).rowcount
            if n != 1:
                raise RuntimeError("Receipt is not pending")
