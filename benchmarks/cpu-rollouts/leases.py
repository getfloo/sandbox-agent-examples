"""Local coordinator with a logical clock and a maximum of two starts per episode."""
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from rollout import execute, score

SCHEMA = """
CREATE TABLE jobs (
    episode INTEGER PRIMARY KEY, state TEXT NOT NULL DEFAULT 'queued',
    attempt INTEGER NOT NULL DEFAULT 0, expires INTEGER, reward INTEGER
);
"""


def setup(db, episodes):
    db.executescript(SCHEMA)
    with db:
        db.executemany('INSERT INTO jobs(episode) VALUES (?)', [(i,) for i in episodes])


def claim(db, episode, now):
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""UPDATE jobs SET state='running', attempt=attempt+1, expires=?
                            WHERE episode=? AND state='queued' AND attempt<2""", (now+10, episode))
        if row.rowcount:
            return db.execute('SELECT attempt FROM jobs WHERE episode=?', (episode,)).fetchone()[0]


def recover(db, episode, attempt, now, *, stopped):
    # Time alone cannot tell us whether the old worker is still executing.
    if not stopped:
        return False
    with db:
        return db.execute("""UPDATE jobs SET state=CASE WHEN attempt<2 THEN 'queued' ELSE 'exhausted' END,
                             expires=NULL WHERE episode=? AND state='running' AND attempt=? AND expires<=?""",
                          (episode, attempt, now)).rowcount == 1


def cancel(db, episode):
    with db:
        return db.execute("""UPDATE jobs SET state='cancelled', expires=NULL
                             WHERE episode=? AND state IN ('queued','running')""",
                          (episode,)).rowcount == 1


def finish(db, episode, attempt, now, output):
    reward = score(episode, output)
    with db:
        return db.execute("""UPDATE jobs SET state='done', reward=?, expires=NULL
                             WHERE episode=? AND state='running' AND attempt=? AND expires>?""",
                          (reward, episode, attempt, now)).rowcount == 1


def replay():
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'queue.db'
        with closing(sqlite3.connect(path)) as db:
            setup(db, [7, 8, 9])
            original = claim(db, 7, 0)
            delayed = execute(7)
            cancel(db, 8)
            running = claim(db, 9, 0)
            cancelled_output = execute(9)
            cancel(db, 9)
        with closing(sqlite3.connect(path)) as db:
            if recover(db, 7, original, 10, stopped=False) or claim(db, 7, 10) is not None:
                raise AssertionError('unknown worker dispatched twice')
            if not recover(db, 7, original, 11, stopped=True):
                raise AssertionError('lost job not recovered')
            replacement = claim(db, 7, 11)
            if finish(db, 7, original, 12, delayed):
                raise AssertionError('late result accepted')
            if not finish(db, 7, replacement, 13, execute(7)):
                raise AssertionError('replacement result lost')
            if claim(db, 8, 14) is not None or finish(db, 9, running, 14, cancelled_output):
                raise AssertionError('cancellation ignored')
            rows = db.execute("SELECT episode,state,attempt,reward FROM jobs ORDER BY episode").fetchall()
            if rows != [(7, 'done', 2, 0), (8, 'cancelled', 0, None), (9, 'cancelled', 1, None)]:
                raise AssertionError(rows)
            print('PASS: 3 starts, 1 valid zero, 2 cancellations, stale result rejected')


if __name__ == '__main__':
    replay()
