"""A late result from a superseded policy cannot complete the new generation."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import astuple, dataclass
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Event

from rollout import ACTOR, ANSWERS, SEED, observation


@dataclass(frozen=True)
class Ticket:
    generation: int
    policy: str
    grader: str = "ascending-v1"
    episode: int = 7
    seed: int = SEED


def setup(path):
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE active(id INTEGER PRIMARY KEY, generation INTEGER, policy TEXT,
                grader TEXT, episode INTEGER, seed INTEGER);
            CREATE TABLE accepted(generation INTEGER PRIMARY KEY, output TEXT, reward INTEGER);
        """)
        with db:
            db.execute("INSERT INTO active VALUES (1,?,?,?,?,?)", astuple(Ticket(1, "reverse")))


def current(db):
    return Ticket(*db.execute("SELECT generation,policy,grader,episode,seed FROM active WHERE id=1").fetchone())


def switch(path, policy):
    if policy not in ("reverse", "ascending"):
        raise ValueError("unknown policy")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE active SET generation=generation+1, policy=? WHERE id=1", (policy,))
        return current(db)


def execute_ticket(ticket):
    obs = observation(ticket.episode)
    obs["descending"] = ticket.policy == "reverse"
    with tempfile.TemporaryDirectory() as work:
        proc = subprocess.run([sys.executable, "-I", "-S", str(ACTOR)], cwd=work,
                              input=json.dumps(obs), text=True, capture_output=True,
                              timeout=10, check=True)
        values = json.loads(proc.stdout)
        if values.get("episode") != ticket.episode:
            raise ValueError("wrong episode")
        return values["values"]


def commit(path, ticket, values):
    # A transaction orders a policy switch against a final grade. Local trusted inputs.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if ticket != current(db):
            return "stale"
        expected = list(ANSWERS[ticket.episode % len(ANSWERS)])
        if not isinstance(values, list) or any(type(x) is not int for x in values) or sorted(values) != expected:
            raise ValueError("invalid CPU result")
        result = (json.dumps(values), int(values == expected))
        old = db.execute("SELECT output,reward FROM accepted WHERE generation=?",
                         (ticket.generation,)).fetchone()
        if old is not None:
            if old != result:
                raise ValueError("conflicting result")
            return "duplicate"
        db.execute("INSERT INTO accepted VALUES (?,?,?)", (ticket.generation, *result))
        return "accepted"


def replay(path):
    setup(path)
    with closing(sqlite3.connect(path)) as db:
        first = current(db)
    completed, release = Event(), Event()

    def delayed():
        values = execute_ticket(first)
        completed.set()
        if not release.wait(15):
            raise TimeoutError("blocked grader")
        return commit(path, first, values)

    with ThreadPoolExecutor(1) as executor:
        original = executor.submit(delayed)
        try:
            if not completed.wait(15):
                raise TimeoutError("actor failed")
            replacement = switch(path, "ascending")
        finally:
            release.set()
        if original.result() != "stale":
            raise RuntimeError("old generation committed")
    output = execute_ticket(replacement)
    if [commit(path, replacement, output) for _ in range(2)] != ["accepted", "duplicate"]:
        raise RuntimeError("bad decision")
    with closing(sqlite3.connect(path)) as db:
        if db.execute("SELECT generation,reward FROM accepted").fetchall() != [(2, 1)]:
            raise RuntimeError("bad grade")
    print("episode 7, generation 1 stale, generation 2 accepted once, reward 1")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", type=Path)
    dest = parser.parse_args().save
    if dest:
        dest.mkdir()
        replay(dest / "policy.db")
    else:
        with tempfile.TemporaryDirectory() as folder:
            replay(Path(folder) / "policy.db")
