"""Complete a fixed batch under one policy. Local trusted controller, one DB per run."""
import argparse
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import tempfile

from policy_switch import Ticket, execute_ticket
from preflight_cost import model
from rollout import ANSWERS

IDS = (6, 7, 8, 9)


def setup(path):
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE policy(generation INTEGER PRIMARY KEY, name TEXT NOT NULL);
            INSERT INTO policy VALUES (1, 'reverse');
            CREATE TABLE grade(generation INTEGER, episode INTEGER, output TEXT, reward INTEGER,
                               PRIMARY KEY(generation, episode));
            CREATE TABLE completion(generation INTEGER PRIMARY KEY, count INTEGER, reward INTEGER);
        """)


def active(db):
    return Ticket(*db.execute("SELECT generation,name FROM policy ORDER BY generation DESC LIMIT 1").fetchone())


def switch(path, name):
    if name not in ("ascending", "reverse"):
        raise ValueError("unknown policy")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO policy(name) VALUES (?)", (name,))
        return active(db)


def missing(db, ticket):
    found = db.execute("SELECT episode FROM grade WHERE generation=?", (ticket.generation,))
    return sorted(set(IDS) - {row[0] for row in found})


def plan(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN")
        ticket = active(db)
        return [replace(ticket, episode=i) for i in missing(db, ticket)]


def submit(path, ticket, values):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        i = ticket.episode
        if type(i) is not int or i not in IDS:
            raise ValueError("unexpected episode")
        if ticket != replace(active(db), episode=i):
            return "stale"
        answer = list(ANSWERS[i % len(ANSWERS)])
        if type(values) is not list or any(type(x) is not int for x in values) or sorted(values) != answer:
            raise ValueError("invalid output")
        key = (ticket.generation, i)
        grade = (json.dumps(values), int(values == answer))
        prior = db.execute("SELECT output,reward FROM grade WHERE generation=? AND episode=?", key).fetchone()
        if prior:
            if prior != grade:
                raise ValueError("conflicting output")
            return "duplicate"
        db.execute("INSERT INTO grade VALUES (?,?,?,?)", (*key, *grade))
        if missing(db, ticket):
            return "accepted"
        db.execute("""INSERT INTO completion SELECT generation,COUNT(*),SUM(reward)
                      FROM grade WHERE generation=? GROUP BY generation""", (ticket.generation,))
        return "complete"


def rows(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT * FROM completion ORDER BY generation").fetchall()


def replay(path):
    setup(path)
    old = plan(path)
    late = execute_ticket(old[2])
    for t in old[:2]:
        submit(path, t, execute_ticket(t))
    switch(path, "ascending")
    for t in plan(path)[2:]:
        submit(path, t, execute_ticket(t))
    remaining = plan(path)
    if [t.episode for t in remaining] != [6, 7] or rows(path):
        raise RuntimeError("mixed generations")
    print("4 distinct IDs across policies, 2/4 current, missing 6 and 7, no completion")
    if submit(path, old[2], late) != "stale":
        raise RuntimeError("late grade accepted")
    for t, expected in zip(remaining, ("accepted", "complete")):
        result = execute_ticket(t)
        if submit(path, t, result) != expected or submit(path, t, result) != "duplicate":
            raise RuntimeError("bad retry")
    if rows(path) != [(2, 4, 4)] or plan(path):
        raise RuntimeError("wrong completion")
    print("generation 2 complete once, 4/4 current, reward 4")


def costs():
    for warm, hits in ((0, 11), (5, 4)):
        single = model(warm, hits)
        batch = model(warm, hits, manifest=True)
        print(f"warm={warm}s hits={hits} repeat={single['repeat']:.9f} "
              f"100 reads={single['check']:.9f} 1 read={batch['check']:.9f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", type=Path)
    dest = parser.parse_args().save
    if dest:
        dest.mkdir()
        replay(dest / "batch.db")
    else:
        with tempfile.TemporaryDirectory() as folder:
            replay(Path(folder) / "batch.db")
    costs()
