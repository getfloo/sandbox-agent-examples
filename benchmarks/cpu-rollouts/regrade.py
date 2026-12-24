"""Replace a faulty rubric on one retained batch. Never regenerate during scoring."""
from contextlib import closing
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from rollout import ANSWERS, SEED, WORKLOAD, execute, score

EPISODES = tuple(range(10))


def initialize(db):
    db.executescript("""
        CREATE TABLE source(episode INTEGER PRIMARY KEY, workload TEXT, seed INTEGER, digest TEXT);
        CREATE TABLE scores(episode INTEGER, grader TEXT, reward INTEGER, digest TEXT,
                            PRIMARY KEY(episode, grader));
    """)


def collect(db, directory):
    with db:
        for episode in EPISODES:
            output = execute(episode)
            score(episode, output)  # Validate the trusted fixture's output contract.
            blob = json.dumps(output, sort_keys=True).encode()
            with (directory / f'{episode}.json').open('xb') as file:
                file.write(blob)
            db.execute('INSERT INTO source VALUES(?,?,?,?)',
                       (episode, WORKLOAD, SEED, sha256(blob).hexdigest()))


def grade(db, directory, revision):
    if revision not in ('membership-v1', 'order-v2'):
        raise ValueError('unknown grader')
    with db:
        db.execute('BEGIN IMMEDIATE')
        sources = db.execute('SELECT * FROM source ORDER BY episode').fetchall()
        if tuple(row[0] for row in sources) != EPISODES:
            raise ValueError('incomplete batch')
        for episode, workload, seed, digest in sources:
            if (workload, seed) != (WORKLOAD, SEED):
                raise ValueError('different run definition')
            blob = (directory / f'{episode}.json').read_bytes()
            if sha256(blob).hexdigest() != digest:
                raise ValueError('changed output')
            output = json.loads(blob)
            ordered = score(episode, output)
            # The old rubric mistakenly ignored order. Preserve its decisions.
            membership = int(sorted(output['values']) == list(ANSWERS[episode % len(ANSWERS)]))
            reward = ordered if revision == 'order-v2' else membership
            db.execute('INSERT OR IGNORE INTO scores VALUES(?,?,?,?)',
                       (episode, revision, reward, digest))
            previous = db.execute('SELECT reward,digest FROM scores WHERE episode=? AND grader=?',
                                  (episode, revision)).fetchone()
            if previous != (reward, digest):
                raise ValueError('conflicting grade')
    return db.execute('SELECT COUNT(*), SUM(reward) FROM scores WHERE grader=?',
                      (revision,)).fetchone()


def second_pass(episodes=1000, actor_seconds=30, grader_seconds=2, retrieval_seconds=0):
    if episodes < 1 or min(actor_seconds, grader_seconds, retrieval_seconds) < 0:
        raise ValueError('check workload')
    rate = D('0.045') + D('0.5') * D('0.015')
    def credits(seconds):
        return rate * seconds * episodes / 3600
    return credits(retrieval_seconds + grader_seconds), credits(actor_seconds + grader_seconds)


def replay():
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        with closing(sqlite3.connect(folder / 'grades.db')) as db:
            initialize(db)
            collect(db, folder)
            if grade(db, folder, 'membership-v1') != (10, 10):
                raise AssertionError('old rubric')
        with closing(sqlite3.connect(folder / 'grades.db')) as db:
            for _ in range(2):
                if grade(db, folder, 'order-v2') != (10, 9):
                    raise AssertionError('new rubric')
            changed = db.execute("""SELECT episode FROM scores GROUP BY episode
                                    HAVING MIN(reward) != MAX(reward)""").fetchall()
            if changed != [(7,)] or db.execute('SELECT COUNT(*) FROM scores').fetchone() != (20,):
                raise AssertionError('wrong grade history')
        print('PASS: 10 saved outputs, only episode 7 changed, 20 grade records')
    saved, rerun = second_pass()
    print(f'Modeled credits for 1000: regrade {saved:.6f}, rerun {rerun:.6f}')


if __name__ == '__main__':
    replay()
