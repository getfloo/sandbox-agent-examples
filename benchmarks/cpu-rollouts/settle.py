"""Recover a batch after a lost commit reply using the existing attempt guard."""
from contextlib import closing
from decimal import Decimal
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import subprocess

from leases import claim, finish, recover, setup
from rollout import SEED, WORKLOAD, execute


def require(value):
    if not value:
        raise RuntimeError("unexpected batch state")


def first(path, count):
    with closing(sqlite3.connect(path)) as db:
        setup(db, range(count))
        with db:
            db.execute("CREATE TABLE batch (policy TEXT, seed INTEGER, episodes INTEGER)")
            db.execute("INSERT INTO batch VALUES (?,?,?)", (WORKLOAD, SEED, count))
        # Two fresh task directories, one stable ID. The old task has stopped
        # but its output is delayed in transit beyond its lease.
        original = claim(db, 7, 0)
        late = execute(7)
        require(not recover(db, 7, original, 10, stopped=False))
        require(recover(db, 7, original, 11, stopped=True))
        epoch = claim(db, 7, 12)
        require(epoch == 2 and not finish(db, 7, original, 13, late))
        require(finish(db, 7, epoch, 14, execute(7)))
    # Simulate a lost response by exiting without sending an acknowledgement.
    return 23


def main():
    count = 1000
    with TemporaryDirectory() as tmp:
        path = Path(tmp, "batch.db")
        child = subprocess.run([sys.executable, "-B", __file__, str(path), str(count)], timeout=30)
        require(child.returncode == 23)
        with closing(sqlite3.connect(path)) as db:
            require(db.execute("SELECT * FROM batch").fetchall() == [(WORKLOAD, SEED, count)])
            require(db.execute("SELECT state,attempt,reward FROM jobs WHERE episode=7").fetchone()
                    == ("done", 2, 0))
            require(claim(db, 7, 15) is None)
            require(not finish(db, 7, 2, 15, {"episode": 7, "values": [8, 5, 1, 1, -3, -9]}))
            for (episode,) in db.execute("SELECT episode FROM jobs WHERE state='queued'").fetchall():
                attempt = claim(db, episode, 20)
                require(finish(db, episode, attempt, 21, execute(episode)))
            grades, starts, reward = db.execute(
                "SELECT COUNT(reward),SUM(attempt),SUM(reward) FROM jobs WHERE state='done'"
            ).fetchone()
            require((grades, starts, reward) == (1000, 1001, 900))
            print(f"grades={grades} starts={starts} reward={reward} zeros={grades-reward}")
            # Modeled seconds, never derived from local wall time.
            vm = starts * (2 * Decimal("0.0525") + 5 * Decimal("0.01875")) / 3600
            print(f"modeled VM credits={vm:.10f} per accepted grade={vm/grades:.12f}")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    elif len(sys.argv) == 3:
        sys.exit(first(sys.argv[1], int(sys.argv[2])))
