"""Recover the unfinished part of a CPU group. Offline, trusted inputs only."""
import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from fanout import TASKS, accept, evaluate

EXPECTED = "0ea2250c54383dffdab7af01f43b74be8eec38f11161647703b442f5c7cac7bb"


def produce(ids, interval, drop):
    for start in range(0, len(ids), interval):
        batch = ids[start:start + interval]
        rows = [[i, evaluate(i)] for i in batch]
        if drop and 7 in batch:
            # Buffered response lost after computation, before publication.
            return 7
        print(json.dumps(rows), flush=True)
        if sys.stdin.readline() != "ok\n":
            return 2
    return 0


def commit(db, expected, line):
    verified = accept(expected, line)
    with db:
        db.executemany("INSERT INTO grades VALUES (?, ?)", verified)


def missing(db, group):
    saved = dict(db.execute("SELECT id, score FROM grades"))
    for i, score in saved.items():
        if i not in TASKS:
            raise ValueError("unexpected task")
        accept([i], json.dumps([[i, score]]))
    return [i for i in group if i not in saved]


def attempt(db, ids, interval, drop):
    cmd = [sys.executable, "-E", "-s", str(Path(__file__).resolve()), "--worker",
           str(interval), str(int(drop)), *map(str, ids)]
    received = 0
    with TemporaryDirectory() as root:
        with subprocess.Popen(cmd, cwd=root, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True) as proc:
            for line in proc.stdout:
                expected = ids[received:received + interval]
                if not expected:
                    raise ValueError("extra checkpoint")
                commit(db, expected, line.rstrip("\n"))
                received += len(expected)
                print("ok", file=proc.stdin, flush=True)
            status = proc.wait()
    if status != (7 if drop else 0) or received != len(ids) - (interval if drop else 0):
        raise RuntimeError("unexpected worker outcome")


def recover(interval, drop):
    if interval not in (1, 2, 4):
        raise ValueError("choose a divisor of four")
    starts, scores, sends = 0, 0, 0
    retry = []
    with TemporaryDirectory() as root:
        ledger = Path(root, "grades.sqlite")
        with sqlite3.connect(ledger) as db:
            db.execute("CREATE TABLE grades(id INTEGER PRIMARY KEY, score INTEGER NOT NULL)")
        db.close()
        for start in range(0, 24, 4):
            group = list(TASKS[start:start + 4])
            for lost in ([True, False] if drop and 7 in group else [False]):
                db = sqlite3.connect(ledger)
                try:
                    ids = missing(db, group)
                    if not ids:
                        raise ValueError("unexpected repeat")
                    if drop and 7 in group and not lost:
                        retry = ids
                    attempt(db, ids, interval, lost)
                    starts += 1
                    scores += len(ids)
                    sends += len(ids) // interval
                finally:
                    db.close()
        db = sqlite3.connect(ledger)
        try:
            rows = db.execute("SELECT id, score FROM grades ORDER BY id").fetchall()
            digest = hashlib.sha256(json.dumps(rows).encode()).hexdigest()
            if digest != EXPECTED:
                raise ValueError("incomplete or incorrect ledger")
        finally:
            db.close()
    return starts, scores, sends, retry


def model(counts, overhead):
    starts, scores, sends, _ = counts
    seconds = starts + 30 * scores + overhead * sends
    return seconds, seconds * 0.0525 / 3600 / len(TASKS)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.exit(produce(list(map(int, sys.argv[4:])), int(sys.argv[2]), bool(int(sys.argv[3]))))
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint-ms", type=int, default=1000)
    args = parser.parse_args()
    if args.checkpoint_ms < 0:
        parser.error("checkpoint cost must be nonnegative")
    for lost in (False, True):
        for size in (1, 2, 4):
            counts = recover(size, lost)
            seconds, credits = model(counts, args.checkpoint_ms / 1000)
            print(f"interval={size} retry={counts[3]} scores={counts[1]} attempted_checkpoints={counts[2]} "
                  f"modeled_s={seconds:g} credits/accepted={credits:.9f}")
    print("PASS 24 verified scores in each ledger", EXPECTED)
