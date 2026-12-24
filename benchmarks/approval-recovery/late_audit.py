"""Match a delayed audit to the original dispatch, never to the latest revision."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from unknown import APP, EXPECTED, TARGET, approve, encode, interrupt, request, revise, setup


def begin(root):
    setup(root)
    with closing(sqlite3.connect(root / APP)) as db, db:
        db.execute("""CREATE TABLE audit(
            event TEXT PRIMARY KEY, attempt INTEGER UNIQUE, record TEXT NOT NULL)""")
    original = request(1, EXPECTED)
    approve(root, original)
    if not interrupt(root, original, "after"):
        raise RuntimeError("no initial attempt")
    revise(root, EXPECTED.replace("401", "402"))


def apply(root, event, record):
    # Called only by the trusted auditor. No dispatch capability in this transaction.
    if not isinstance(event, str) or not event.strip():
        raise ValueError("missing event")
    body = encode(record)
    with closing(sqlite3.connect(root / APP)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT event,record FROM audit WHERE attempt=1").fetchone()
        if prior is not None:
            if prior != (event, body):
                raise ValueError("conflicting audit")
            return "already confirmed"
        updated = db.execute("""UPDATE attempt SET state='confirmed'
            WHERE id=1 AND state='unknown' AND approved=?""", (body,))
        if updated.rowcount != 1:
            raise ValueError("no matching dispatch")
        db.execute("INSERT INTO audit VALUES (?,1,?)", (event, body))
        return "confirmed"


def replay(root):
    begin(root)
    # Stand-in for independent inspection of a destination record, outside the worker.
    target = root / TARGET
    raw = target.read_bytes()
    record = json.loads(raw)
    first = apply(root, "receipt-01", record)
    again = apply(root, "receipt-01", record)
    with closing(sqlite3.connect(root / APP)) as db:
        current = db.execute("SELECT revision,payload,approval FROM current").fetchall()
        confirmed = db.execute("SELECT approved FROM attempt WHERE state='confirmed'").fetchall()
        count = db.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
    if (first != "confirmed" or again != "already confirmed" or count != 1
            or current != [(2, EXPECTED.replace("401", "402"), None)]
            or confirmed != [(encode(request(1, EXPECTED)),)]
            or raw != target.read_bytes() or len(raw.splitlines()) != 1):
        raise RuntimeError("incorrect revision or duplicate delivery")
    print("revision 1 confirmed, revision 2 unapproved, 1 audit, 1 mock write")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", type=Path)
    output = parser.parse_args().save
    if output:
        output.mkdir()
        replay(output)
    else:
        with tempfile.TemporaryDirectory() as folder:
            replay(Path(folder))
