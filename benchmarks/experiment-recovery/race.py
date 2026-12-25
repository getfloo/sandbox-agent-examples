"""Four deliveries contend for one controller-owned validation result."""
from contextlib import closing
from dataclasses import astuple, dataclass, replace
import multiprocessing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from restart import (VALIDATION, candidate, decide, definition_id, digest,
                     final_score, initialize, score, submit, winner)


@dataclass(frozen=True)
class Request:
    experiment: str
    trial: str
    parent: str
    revision: str
    definition: str


def publish(path, request, source, stop="normal"):
    # One database per experiment in this demo. Only the trusted evaluator
    # writes the validation row. Callers cannot supply a replacement score.
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT experiment, trial, parent, revision, definition, points "
                         "FROM validation WHERE id=1").fetchone()
        if (not row or row[:-1] != astuple(request) or digest(source) != request.revision
                or request.definition != definition_id()):
            return "rejected"
        return decide(db, request.trial, request.parent, source, request.definition,
                      lambda: row[-1], stop)


def contender(gate, path, request, source):
    gate.wait(timeout=15)
    # Successful commit exits 32 before replying. A retry returns the old row.
    result = publish(path, request, source, "after")
    raise SystemExit({"rejected": 21, "replayed 4 1": 22}[result])


def race(path, request, source):
    ctx = multiprocessing.get_context("spawn")
    gate = ctx.Barrier(4)
    wrong = candidate(3)  # also scores 4/4, but cannot claim this result
    if score(wrong, VALIDATION) != 4:
        raise AssertionError("expected a tied revision")
    deliveries = [
        (request, source), (request, source),
        (replace(request, experiment="different"), source),
        (replace(request, revision=digest(wrong)), wrong),
    ]
    children = [ctx.Process(target=contender, args=(gate, path, key, program))
                for key, program in deliveries]
    try:
        for child in children:
            child.start()
        for child in children:
            child.join(timeout=20)
        codes = [p.exitcode for p in children]
        if set(codes[:2]) != {22, 32} or codes[2:] != [21, 21]:
            raise AssertionError(codes)
    finally:
        for child in children:
            if child.is_alive():
                child.terminate()
                child.join(timeout=5)


def replay(path):
    with closing(sqlite3.connect(path)) as db:
        initialize(db)
        db.execute("""CREATE TABLE validation(
            id INTEGER PRIMARY KEY, experiment TEXT, trial TEXT, parent TEXT,
            revision TEXT, definition TEXT, points INTEGER)""")
        submit(path, "base", "empty", 0, "normal")
        _, parent, baseline = winner(db)
        if baseline != 2:
            raise AssertionError("wrong baseline")
        source = candidate(2)
        request = Request("cutoffs", "step-1", parent, digest(source), definition_id())
        # Score outside the write transaction. The candidate receives inputs only.
        points = score(source, VALIDATION)
        with db:
            db.execute("INSERT INTO validation VALUES (1,?,?,?,?,?,?)",
                       (*astuple(request), points))

    race(path, request, source)
    if publish(path, request, source) != "replayed 4 1":
        raise AssertionError("restart did not recover the decision")
    for invalid in (replace(request, trial="other"), replace(request, parent="stale"),
                    replace(request, definition="different")):
        if publish(path, invalid, source) != "rejected":
            raise AssertionError("different trial, parent or definition accepted")
    if publish(path, request, candidate(3)) != "rejected":
        raise AssertionError("substituted source accepted")

    with closing(sqlite3.connect(path)) as db:
        rows = db.execute("SELECT trial, revision, score, accepted FROM log ORDER BY rowid").fetchall()
        if rows != [("base", parent, 2, 1), ("step-1", request.revision, 4, 1)]:
            raise AssertionError("unexpected decision log")
        saved, revision, high = winner(db)
        if (saved, revision, high) != (source, request.revision, 4):
            raise AssertionError("wrong committed revision")
    print("4 deliveries: 1 committed before exit, 1 replay, 2 rejected")
    print("restart: baseline plus one improvement, validation 4/4")
    # Final labels have no role in choosing or publishing the cutoff.
    if final_score(saved) != 3:
        raise AssertionError("final test failed")
    print("final test 3/3 after selection")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        replay(Path(tmp) / "experiment.sqlite")
