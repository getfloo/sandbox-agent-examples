"""Crash a controller on either side of commit. Only fixed, trusted programs run."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

# Model selection uses validation. Only the last step opens a separate test set.
VALIDATION = [(0, 0), (1, 0), (3, 1), (4, 1)]
RUBRIC = "integer-cutoff-v1"


def digest(data):
    return sha256(data).hexdigest()


def candidate(cutoff):
    return f"""import json, sys
print(json.dumps([int(x >= {cutoff}) for x in json.load(sys.stdin)]))
""".encode()


def score(source, rows):
    with TemporaryDirectory() as directory:
        path = Path(directory) / "rule.py"
        path.write_bytes(source)
        result = subprocess.run(
            [sys.executable, "-IB", str(path)], cwd=directory,
            input=json.dumps([x for x, _ in rows]).encode(),
            stdout=subprocess.PIPE, timeout=5, check=True,
        )
    predictions = json.loads(result.stdout)
    if len(predictions) != len(rows) or any(type(x) is not int for x in predictions):
        raise ValueError("invalid result")
    return sum(x == row[1] for x, row in zip(predictions, rows))


def winner(db):
    row = db.execute("SELECT source, revision, score FROM best WHERE id = 1").fetchone()
    if not row:
        return None, "empty", -1
    if digest(row[0]) != row[1]:
        raise ValueError("damaged accepted program")
    return row


def final_score(source):
    return score(source, [(2, 1), (8, 1), (-1, 0)])


def definition_id():
    return digest(json.dumps([RUBRIC, VALIDATION]).encode())


def initialize(db):
    db.executescript("""
      CREATE TABLE log(trial TEXT PRIMARY KEY, parent TEXT, revision TEXT,
                       definition TEXT, score INTEGER, accepted INTEGER);
      CREATE TABLE best(id INTEGER PRIMARY KEY, source BLOB, revision TEXT, score INTEGER);
    """)


def submit(path, trial, parent, cutoff, stop):
    source = candidate(cutoff)
    db = sqlite3.connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        return decide(db, trial, parent, source, definition_id(),
                      lambda: score(source, VALIDATION), stop)
    finally:
        db.close()


def decide(db, trial, parent, source, definition, measure, stop):
    revision = digest(source)
    previous = db.execute("SELECT parent, revision, definition, score, accepted FROM log WHERE trial=?",
                          (trial,)).fetchone()
    if previous:
        if previous[:3] != (parent, revision, definition):
            raise ValueError("conflicting retry")
        db.rollback()
        return f"replayed {previous[3]} {previous[4]}"
    if db.execute("SELECT 1 FROM log WHERE definition != ?", (definition,)).fetchone():
        raise ValueError("definition changed")
    _, current, high = winner(db)
    if current != parent:
        raise ValueError("stale parent")
    points = measure()
    accepted = points > high
    db.execute("INSERT INTO log VALUES (?,?,?,?,?,?)",
               (trial, parent, revision, definition, points, accepted))
    if accepted:
        db.execute("INSERT OR REPLACE INTO best VALUES (1,?,?,?)", (source, revision, points))
    if stop == "before":
        os._exit(31)
    db.commit()
    if stop == "after":
        os._exit(32)
    return "accepted" if accepted else "kept"


def replay():
    with TemporaryDirectory() as directory:
        path = Path(directory) / "history.sqlite"
        db = sqlite3.connect(path)
        initialize(db)

        def run(trial, parent, cutoff, stop="normal", expected=0):
            child = subprocess.run(
                [sys.executable, "-IB", str(Path(__file__).resolve()), str(path),
                 trial, parent, str(cutoff), stop], capture_output=True, timeout=10,
            )
            if child.returncode != expected:
                raise RuntimeError(child.stderr.decode() or "unexpected child exit")
            return child.stdout.decode().strip()

        def check(points, count):
            source, revision, current = winner(db)
            rows = db.execute("SELECT count(*) FROM log").fetchone()[0]
            if current != points or rows != count or score(source, VALIDATION) != points:
                raise AssertionError("winner and log disagree")
            return revision

        run("base", "empty", 0)
        base = check(2, 1)
        run("one", base, 1, "before", 31)
        check(2, 1)
        print("before commit: 2/4 retained, one row")
        run("one", base, 1)
        first = check(3, 2)
        run("two", first, 2, "after", 32)
        second = check(4, 3)
        if run("two", first, 2) != "replayed 4 1":
            raise AssertionError("lost acknowledgement repeated the decision")
        check(4, 3)
        print("after commit: 4/4 retained, retry returned the original decision")
        for trial, parent, cutoff, reason in [
            ("two", first, 3, "conflicting retry"), ("late", first, 1, "stale parent")
        ]:
            if run(trial, parent, cutoff, expected=2) != reason:
                raise AssertionError(reason)
        run("tie", second, 3)
        run("worse", second, 4)
        if check(4, 5) != second:
            raise AssertionError("a tie or regression replaced the winner")
        decisions = db.execute("SELECT score, accepted FROM log ORDER BY rowid").fetchall()
        if decisions != [(2, 1), (3, 1), (4, 1), (4, 0), (3, 0)]:
            raise AssertionError(decisions)
        source, _, _ = winner(db)
        db.close()
        if final_score(source) != 3:
            raise AssertionError("final test failed")
        print("5 decisions, 3 accepted including baseline, final test 3/3")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        replay()
    else:
        _, path, trial, parent, cutoff, stop = sys.argv
        try:
            print(submit(path, trial, parent, int(cutoff), stop))
        except ValueError as error:
            print(error)
            raise SystemExit(2)
