"""Merge overlapping, pre-authorized local CPU result shards into one run."""
import argparse
from contextlib import closing
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

from rollout import SEED, WORKLOAD, execute, score

RUN = "trial-1"
VERSION = (RUN, WORKLOAD, SEED, "sort-grader-1")
IDS = tuple(range(12))
PLAN = {"first": IDS[:8], "retry": IDS[6:], "missing": IDS[8:]}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def shard(name):
    return dict(version=list(VERSION), name=name,
                rows=[execute(i) for i in PLAN[name]])


def start(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE results (episode INTEGER PRIMARY KEY, output TEXT, reward INTEGER);
            CREATE TABLE receipts (name TEXT PRIMARY KEY, digest TEXT);
            CREATE TABLE completion (run TEXT PRIMARY KEY, count INTEGER, reward INTEGER,
                                     digest TEXT);
            CREATE TABLE manifest (value TEXT);
        """)
        db.execute("INSERT INTO manifest VALUES (?)", (canonical([VERSION, PLAN]),))


def merge(path, batch):
    name = batch["name"]
    rows = batch["rows"]
    if (name not in PLAN or canonical(batch["version"]) != canonical(VERSION)
            or not isinstance(rows, list) or len(rows) != len(PLAN[name])):
        raise ValueError("wrong plan")
    verified = [(i, canonical(row), score(i, row)) for i, row in zip(PLAN[name], rows)]
    fingerprint = hashlib.sha256(canonical(verified).encode()).hexdigest()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT value FROM manifest").fetchall() != [(canonical([VERSION, PLAN]),)]:
            raise ValueError("wrong run")
        prior = db.execute("SELECT digest FROM receipts WHERE name=?", (name,)).fetchone()
        if prior and prior != (fingerprint,):
            raise ValueError("changed receipt")
        inserted = 0
        for episode, output, reward in verified:
            old = db.execute("SELECT output,reward FROM results WHERE episode=?", (episode,)).fetchone()
            if old is None:
                db.execute("INSERT INTO results VALUES (?,?,?)", (episode, output, reward))
                inserted += 1
            elif old != (output, reward):
                raise ValueError("conflicting episode")
        db.execute("INSERT OR IGNORE INTO receipts VALUES (?,?)", (name, fingerprint))
        grades = db.execute("SELECT * FROM results ORDER BY episode").fetchall()
        for i, output, reward in grades:
            if i not in IDS or score(i, json.loads(output)) != reward:
                raise ValueError("invalid stored grade")
        if tuple(i for i, _, _ in grades) == IDS:
            digest = hashlib.sha256(canonical(grades).encode()).hexdigest()
            record = (RUN, len(IDS), sum(g[2] for g in grades), digest)
            db.execute("INSERT OR IGNORE INTO completion VALUES (?,?,?,?)", record)
            if db.execute("SELECT * FROM completion").fetchall() != [record]:
                raise ValueError("completion mismatch")
        return inserted


def completed(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT * FROM completion").fetchall()


def estimate(starts):
    # A separate fixed-duration model, independent of local runtime.
    active = D("0.045") + D("0.5") * D("0.015")
    floor = D("0.25") * D("0.045") + D("0.5") * D("0.015")
    vm = starts * (30 * active + 5 * floor) / 3600
    worker = (10 * active + 140 * D("0.5") * D("0.015")) / 3600
    storage = 12 * (D(4) / 1024 * D("0.0334") + D("0.009018") / 1000)
    return (vm + worker + storage) / 12


def replay(root):
    first = shard("first")
    retry = shard("retry")
    for batch in (first, retry):
        (root / (batch["name"] + ".json")).write_text(canonical(batch))
    path = root / "run.db"
    start(path)
    if merge(path, first) != 8 or completed(path):
        raise RuntimeError("premature completion")
    if merge(path, retry) != 4:
        raise RuntimeError("overlap counted")
    # Reopen the saved response as if the acknowledgment never reached the sender.
    if merge(path, json.loads((root / "retry.json").read_text())) != 0:
        raise RuntimeError("repeated delivery")
    final = completed(path)
    if len(final) != 1 or final[0][:3] != (RUN, 12, 11):
        raise RuntimeError(final)
    print("14 executions, 12 grades, reward 11, 1 completion, replay added 0")
    print("modeled credits per grade", *(f"{n} starts={estimate(n):.9f}" for n in (14, 12)))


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
