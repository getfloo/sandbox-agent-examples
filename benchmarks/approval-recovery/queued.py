"""Serialize revocation against local dispatch admission. No external side effect."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile

from corrections import SCOPE, change, example, setup


def enqueue(path):
    setup(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE decisions(owner TEXT, action_id TEXT, decision TEXT,
                      snapshot TEXT, PRIMARY KEY(owner,action_id))""")
    for owner in ("north", "south"):
        correction = example(owner)
        change(path, "review-" + owner[0], correction, "review")
        change(path, "dispatch-" + owner[0], correction, "dispatch")


def decide(path, actor, correction, action):
    role = {"revoke": "review", "admit": "dispatch"}.get(action)
    if role is None or SCOPE.get(actor) != (correction.owner, role):
        raise PermissionError("wrong role or owner")
    key = (correction.owner, correction.action_id)
    snapshot = correction.snapshot()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT decision,snapshot FROM decisions WHERE owner=? AND action_id=?",
                           key).fetchone()
        if prior:
            if prior[1] != snapshot:
                raise ValueError("changed action")
            return "already " + prior[0]
        queued = db.execute("SELECT snapshot FROM outbox WHERE owner=? AND action_id=?", key).fetchone()
        if queued != (snapshot,):
            raise ValueError("queue mismatch")
        if action == "admit":
            grant = db.execute("SELECT snapshot FROM approvals WHERE owner=? AND action_id=?", key).fetchone()
            if grant != (snapshot,):
                raise PermissionError("approval missing or changed")
            report = db.execute("SELECT revision,destination,payload FROM reports WHERE owner=? AND job=?",
                                (correction.owner, correction.job)).fetchone()
            if report != (correction.revision, correction.destination, correction.payload):
                raise ValueError("stale report")
        outcome = "admitted" if action == "admit" else "revoked"
        db.execute("INSERT INTO decisions VALUES (?,?,?,?)", (*key, outcome, snapshot))
        return outcome


def replay(path):
    enqueue(path)
    north, south = example("north"), example("south")
    results = [
        decide(path, "review-n", north, "revoke"),
        decide(path, "dispatch-n", north, "admit"),
        decide(path, "dispatch-s", south, "admit"),
        decide(path, "review-s", south, "revoke"),
    ]
    if results != ["revoked", "already revoked", "admitted", "already admitted"]:
        raise RuntimeError("unexpected queue decisions")
    print("2 queued, north revoked, south admitted once, 0 external sends")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", type=Path)
    dest = parser.parse_args().save
    if dest:
        dest.mkdir()
        replay(dest / "queue.db")
    else:
        with tempfile.TemporaryDirectory() as folder:
            replay(Path(folder) / "queue.db")
