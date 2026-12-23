"""Trusted toy programs and a durable decision journal. No external tools."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import subprocess
import sys

PROGRAMS = {
    'base': lambda n: 0 if n > 5100 else 599,
    'memorized': lambda n: 0 if n == 5001 else 599,
    'fix': lambda n: 0 if n >= 5000 else 599,
    'equivalent': lambda n: 599 if n < 5000 else 0,
}
TRAIN = {4999: 599, 5001: 0}
VALIDATE = {5000: 0, 5500: 0}
GRADER = 'shipping-v1'


def passed(name, cases):
    return {x for x, expected in cases.items() if PROGRAMS[name](x) == expected}


def init(db):
    db.executescript("""
    CREATE TABLE current (id INTEGER PRIMARY KEY, revision INTEGER, program TEXT, grader TEXT);
    CREATE TABLE trials (id TEXT PRIMARY KEY, base INTEGER, grader TEXT, patch TEXT, outcome TEXT);
    CREATE UNIQUE INDEX one_winner ON trials(base) WHERE outcome='accepted';
    """)
    with db:
        db.execute("INSERT INTO current VALUES (1,0,'base',?)", (GRADER,))


def submit(db, trial, patch):
    if patch not in PROGRAMS:
        raise ValueError('unknown candidate')
    with db:
        db.execute("""INSERT INTO trials SELECT ?,revision,grader,?,NULL
                      FROM current WHERE id=1""", (trial, patch))


def decide(db, trial, stop=None):
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT base,grader,patch,outcome FROM trials WHERE id=?', (trial,)).fetchone()
        if row is None:
            raise ValueError('unknown trial')
        base, grader, patch, recorded = row
        if recorded is not None:
            return recorded
        revision, winner, active = db.execute('SELECT revision,program,grader FROM current WHERE id=1').fetchone()
        if active != grader or active != GRADER:
            result = 'grader changed'
        elif revision != base:
            result = 'stale'
        elif not (passed(patch, TRAIN) >= passed(winner, TRAIN)
                  and passed(patch, VALIDATE) > passed(winner, VALIDATE)):
            result = 'rejected'
        else:
            db.execute('UPDATE current SET revision=revision+1,program=? WHERE id=1', (patch,))
            result = 'accepted'
        if stop == 'before':
            raise SystemExit(75)
        db.execute('UPDATE trials SET outcome=? WHERE id=?', (result, trial))
    if stop == 'after':
        raise SystemExit(75)
    return result


def state(file):
    with closing(sqlite3.connect(file)) as db:
        winner = db.execute("SELECT revision,program FROM current").fetchone()
        outcomes = dict(db.execute('SELECT id,outcome FROM trials'))
    return winner, outcomes


def replay():
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'jobs.db'
        with closing(sqlite3.connect(path)) as db:
            init(db)
            submit(db, 'A', 'fix')
            submit(db, 'B', 'equivalent')
        def worker(trial, mode='run'):
            result = subprocess.run([sys.executable, str(Path(__file__).resolve()), str(path), trial, mode],
                                    cwd=tmp, capture_output=True, text=True, timeout=15)
            if result.returncode != (0 if mode == 'run' else 75):
                raise RuntimeError(result.stderr)
            return result.stdout.strip()
        worker('A', 'before')
        if state(path) != ((0, 'base'), {'A': None, 'B': None}):
            raise AssertionError('partial winner')
        worker('B', 'after')
        if state(path) != ((1, 'equivalent'), {'A': None, 'B': 'accepted'}):
            raise AssertionError('lost decision')
        if worker('B') != 'accepted' or worker('A') != 'stale':
            raise AssertionError('unexpected replay')
        if state(path) != ((1, 'equivalent'), {'A': 'stale', 'B': 'accepted'}):
            raise AssertionError('duplicate update')
        print('PASS: revision 1, B accepted once, A stale')


if __name__ == '__main__':
    if len(sys.argv) == 1:
        replay()
    else:
        with closing(sqlite3.connect(sys.argv[1])) as connection:
            print(decide(connection, sys.argv[2], sys.argv[3]))
