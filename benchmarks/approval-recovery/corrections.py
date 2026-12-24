"""Two owners can issue correction 7 for the same report without sharing approval."""
import argparse
from contextlib import closing
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

from replay import EXPECTED

# The fixture supplies the authenticated actor. Never take it from a submitted form.
SCOPE = {"review-n": ("north", "review"), "review-s": ("south", "review"),
         "dispatch-n": ("north", "dispatch"), "dispatch-s": ("south", "dispatch")}


@dataclass(frozen=True)
class Correction:
    owner: str
    job: str
    revision: int
    action_id: str
    destination: str
    payload: str

    def snapshot(self):
        data = asdict(self)
        data["digest"] = hashlib.sha256(self.payload.encode()).hexdigest()
        return json.dumps(data, sort_keys=True)


def example(owner):
    return Correction(owner, "week-7", 2, "correction-7", owner + "-inbox",
                      EXPECTED.replace("401", "402"))


def setup(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE reports(owner TEXT, job TEXT, revision INTEGER,
                destination TEXT, payload TEXT, PRIMARY KEY(owner,job));
            CREATE TABLE approvals(owner TEXT, action_id TEXT, job TEXT, revision INTEGER,
                snapshot TEXT, PRIMARY KEY(owner,action_id), UNIQUE(owner,job,revision));
            CREATE TABLE outbox(owner TEXT, action_id TEXT, snapshot TEXT,
                PRIMARY KEY(owner,action_id));
        """)
        for owner in ("north", "south"):
            c = example(owner)
            db.execute("INSERT INTO reports VALUES (?,?,?,?,?)",
                       (owner, c.job, c.revision, c.destination, c.payload))


def change(path, actor, c, operation):
    if SCOPE.get(actor) != (c.owner, operation) or not c.action_id.strip():
        raise PermissionError("wrong scope")
    key = (c.owner, c.action_id)
    snapshot = c.snapshot()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        report = db.execute("SELECT revision,destination,payload FROM reports WHERE owner=? AND job=?",
                            (c.owner, c.job)).fetchone()
        if report != (c.revision, c.destination, c.payload):
            raise ValueError("stale or changed report")
        grant = db.execute("SELECT snapshot FROM approvals WHERE owner=? AND action_id=?", key).fetchone()
        if operation == "review":
            if grant == (snapshot,):
                return "already approved"
            try:
                db.execute("INSERT INTO approvals VALUES (?,?,?,?,?)",
                           (*key, c.job, c.revision, snapshot))
            except sqlite3.IntegrityError as exc:
                raise ValueError("changed action or duplicate revision") from exc
            return "approved"
        if grant != (snapshot,):
            raise PermissionError("no matching grant")
        prior = db.execute("SELECT snapshot FROM outbox WHERE owner=? AND action_id=?", key).fetchone()
        if prior is None:
            db.execute("INSERT INTO outbox VALUES (?,?,?)", (*key, snapshot))
            return "queued"
        if prior != (snapshot,):
            raise ValueError("conflicting entry")
        return "already queued"


def replay(path):
    setup(path)
    north, south = map(example, ("north", "south"))
    change(path, "review-n", north, "review")
    try:
        change(path, "dispatch-s", south, "dispatch")
    except PermissionError:
        pass
    else:
        raise RuntimeError("cross-owner approval")
    change(path, "review-s", south, "review")
    for c in (north, south):
        actor = "dispatch-" + c.owner[0]
        if [change(path, actor, c, "dispatch") for _ in range(2)] != ["queued", "already queued"]:
            raise RuntimeError("unexpected delivery count")
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT owner,action_id,snapshot FROM outbox ORDER BY owner").fetchall()
    if rows != [(c.owner, c.action_id, c.snapshot()) for c in (north, south)]:
        raise RuntimeError("incorrect recipients")
    print("same correction ID, 2 owners, 2 queue entries, 0 external sends")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", type=Path)
    dest = parser.parse_args().save
    if dest:
        dest.mkdir()
        replay(dest / "corrections.db")
    else:
        with tempfile.TemporaryDirectory() as folder:
            replay(Path(folder) / "corrections.db")
