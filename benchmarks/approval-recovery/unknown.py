"""What if a destination can append but cannot confirm or deduplicate a write?"""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import select
import sqlite3
import subprocess
import sys
import tempfile

from replay import EXPECTED

APP = "controller.db"
TARGET = "mock-inbox.jsonl"
JOB = ("north", "week-7", "append-report", "operations")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def request(revision, payload):
    owner, job, action, destination = JOB
    return dict(owner=owner, job=job, action=action, destination=destination,
                revision=revision, payload=payload,
                sha256=hashlib.sha256(payload.encode()).hexdigest())


def setup(root):
    with closing(sqlite3.connect(root / APP)) as db, db:
        db.executescript("""
            CREATE TABLE current (revision INTEGER, payload TEXT, approval TEXT, enabled INTEGER);
            CREATE TABLE attempt (id INTEGER PRIMARY KEY CHECK (id=1), approved TEXT,
                                  state TEXT CHECK(state IN ('unknown','confirmed')));
        """)
        db.execute("INSERT INTO current VALUES (1,?,NULL,1)", (EXPECTED,))


def approve(root, reviewed):
    with closing(sqlite3.connect(root / APP)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        actual = request(*db.execute("SELECT revision,payload FROM current").fetchone())
        if encode(actual) != encode(reviewed):
            raise ValueError("review is stale")
        db.execute("UPDATE current SET approval=?", (encode(actual),))


def revise(root, payload):
    with closing(sqlite3.connect(root / APP)) as db, db:
        db.execute("UPDATE current SET revision=revision+1,payload=?,approval=NULL", (payload,))


def reserve(root, reviewed):
    # One fixed logical action. A new revision cannot erase an unresolved attempt.
    with closing(sqlite3.connect(root / APP)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT state FROM attempt").fetchone()
        if row:
            return None
        revision, payload, approval, enabled = db.execute("SELECT * FROM current").fetchone()
        if not enabled or approval != encode(request(revision, payload)) or approval != encode(reviewed):
            return None
        db.execute("INSERT INTO attempt VALUES (1,?,'unknown')", (approval,))
        return approval


def status(root):
    # A restarted controller has no read access to the mock inbox through this interface.
    with closing(sqlite3.connect(root / APP)) as db:
        row = db.execute("SELECT state FROM attempt").fetchone()
        return row[0] if row else "unclaimed"


def reconcile(root, independent_record):
    # Trusted operator input, supplied separately after inspecting the fixture.
    with closing(sqlite3.connect(root / APP)) as db, db:
        changed = db.execute("""UPDATE attempt SET state='confirmed'
            WHERE id=1 AND state='unknown' AND approved=?""", (encode(independent_record),))
        return changed.rowcount == 1


def worker(root, approved, stop):
    if stop == "after":
        # No unique key. A repeated call would append a second report.
        with (root / TARGET).open("a", encoding="utf-8") as f:
            f.write(approved + "\n")
            f.flush()
            os.fsync(f.fileno())
    print("paused", flush=True)
    sys.stdin.readline()  # controller stops this process before any reply


def interrupt(root, reviewed, stop):
    if stop not in {"before", "after"}:
        raise ValueError("unknown stop point")
    approved = reserve(root, reviewed)
    if approved is None:
        return False
    # The child reads only the immutable snapshot. No shell or network.
    with subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--child", stop],
                          cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as proc:
        try:
            proc.stdin.write(approved + "\n")
            proc.stdin.flush()
            if not select.select([proc.stdout], [], [], 10)[0] or proc.stdout.readline() != "paused\n":
                raise RuntimeError("worker failed before stop point")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if proc.returncode == 0:
            raise RuntimeError("expected interrupted child")
    return True


def replay(root):
    for stop in ("before", "after"):
        case = root / stop
        case.mkdir()
        setup(case)
        reviewed = request(1, EXPECTED)
        approve(case, reviewed)
        if not interrupt(case, reviewed, stop):
            raise RuntimeError("expected one claim")
        # A fresh interpreter checks the controller only.
        state = subprocess.check_output([sys.executable, str(Path(__file__).resolve()),
                                         "--recover"], cwd=case, text=True, timeout=10).strip()
        if state != "unknown" or reserve(case, reviewed) is not None:
            raise RuntimeError("unsafe retry")
        revise(case, EXPECTED)
        approve(case, request(2, EXPECTED))
        if reserve(case, request(2, EXPECTED)) is not None:
            raise RuntimeError("revision bypassed the hold")
        # Inspect the destination as a separate test observer, never as retry logic.
        target = case / TARGET
        lines = target.read_text().splitlines() if target.exists() else []
        if lines != ([encode(reviewed)] if stop == "after" else []):
            raise RuntimeError("unexpected side effect")
        if lines and not reconcile(case, json.loads(lines[0])):
            raise RuntimeError("record mismatch")
        print(stop, state, "writes", len(lines), "after audit", status(case))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--save", type=Path)
    mode.add_argument("--child", choices=["before", "after"], help=argparse.SUPPRESS)
    mode.add_argument("--recover", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        worker(Path.cwd(), sys.stdin.readline().rstrip("\n"), args.child)
    elif args.recover:
        print(status(Path.cwd()))
    elif args.save:
        args.save.mkdir()
        replay(args.save)
    else:
        with tempfile.TemporaryDirectory() as d:
            replay(Path(d))
