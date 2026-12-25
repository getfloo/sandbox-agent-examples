"""A trusted coordinator and a deterministic 1,024-file workspace, local only."""
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from entries import plan, sample, verify

TASK = ("student-A", "extract-42")
INPUT = "fixture-v1"
SLOTS = plan(1024).paths + 1  # include the new attempt root


def reserve(db, revision, available):
    # Serialize claims only. The slow operation runs outside the transaction.
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT revision, attempt, state FROM jobs WHERE owner=? AND job=?",
                         TASK).fetchone()
        attempt = 1
        if row:
            prior, attempt, state = row
            if prior != revision:
                return "conflict", attempt
            if state != "failed":
                return state, attempt
            attempt += 1
        if available is None or available < SLOTS:
            return "insufficient", attempt
        if row:
            db.execute("UPDATE jobs SET attempt=?, state='active' WHERE owner=? AND job=?",
                       (attempt, *TASK))
        else:
            db.execute("INSERT INTO jobs VALUES (?, ?, ?, ?, 'active')", (*TASK, revision, attempt))
        return "start", attempt


def finish(db, attempt, state):
    with db:
        update = db.execute(
            "UPDATE jobs SET state=? WHERE owner=? AND job=? AND attempt=? AND state='active'",
            (state, *TASK, attempt))
        if update.rowcount != 1:
            raise RuntimeError("stale attempt")


def deliver(root, revision, available, stop=None):
    with closing(sqlite3.connect(root / "control.db")) as db:
        state, attempt = reserve(db, revision, available)
        tree = root / f"attempt-{attempt}"
        if state == "done":
            verify(tree)  # even a committed receipt can point to damaged bytes
            return "reused"
        if state != "start":
            return state
        tree.mkdir()
        if stop == "partial":
            sample(tree, count=128)
            raise SystemExit(71)
        sample(tree)
        verify(tree)
        finish(db, attempt, "done")
        if stop == "lost-ack":
            raise SystemExit(72)
        return "published"


def initialize(root):
    with closing(sqlite3.connect(root / "control.db")) as db:
        db.execute("""CREATE TABLE jobs (owner TEXT, job TEXT, revision TEXT, attempt INTEGER,
                      state TEXT, PRIMARY KEY(owner, job))""")


def replay(root):
    initialize(root)

    def run(expected, *, stop="none", available=SLOTS, revision=INPUT):
        result = subprocess.run([sys.executable, __file__, str(root), revision,
                                 str(available), stop], capture_output=True, text=True, timeout=30)
        observed = result.returncode or result.stdout.strip()
        if observed != expected:
            raise RuntimeError((expected, observed, result.stderr))

    run("insufficient", available=SLOTS - 1)
    if list(root.glob("attempt-*")):
        raise RuntimeError("started without space")
    run(71, stop="partial")
    partial = root / "attempt-1"
    if len(list(partial.rglob("*"))) != 130:
        raise RuntimeError("expected 128 files and two directories")
    run("active")  # a lost reply alone does not authorize another start
    # The parent knows the first process exited before publication.
    with closing(sqlite3.connect(root / "control.db")) as db:
        finish(db, 1, "failed")
    run(72, stop="lost-ack")
    run("reused", available=0)
    run("conflict", revision="fixture-v2")
    with closing(sqlite3.connect(root / "control.db")) as db:
        try:
            finish(db, 1, "done")
        except RuntimeError as exc:
            if str(exc) != "stale attempt":
                raise
        else:
            raise RuntimeError("stale commit succeeded")
        if db.execute("SELECT attempt, state FROM jobs").fetchall() != [(2, "done")]:
            raise RuntimeError("wrong receipt")
    if len(list(root.glob("attempt-*"))) != 2:
        raise RuntimeError("duplicate launch")

    damaged = root / "attempt-2/data/0/0"
    damaged.write_bytes(b"x" * 128)
    try:
        deliver(root, INPUT, SLOTS)
    except ValueError as exc:
        if str(exc) != "unexpected content":
            raise
    else:
        raise RuntimeError("accepted a same-length change")
    print("partial=128 verified=1024 starts=2 receipts=1 duplicate_starts=0")
    print("blocked short budget, busy job, changed input, stale commit and damaged bytes")
    large = plan(500_000)
    print(f"PLAN ONLY two complete trees: {large.paths * 2} paths excluding roots")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with TemporaryDirectory() as tmp:
            replay(Path(tmp))
    else:
        print(deliver(Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4]))
