"""One trusted coordinator, fresh SQLite connections and two local workers."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier

# A single synthetic report, revision 1. Integer times are coordinator test ticks.
INPUTS = [700, 500]
CHECKPOINT = sum(INPUTS)
TOTAL = CHECKPOINT - 100


def initialize(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE job(id INTEGER PRIMARY KEY, generation INTEGER, deadline INTEGER,
                             checkpoint INTEGER, total INTEGER);
            INSERT INTO job VALUES(1, 1, 10, NULL, NULL);
        """)


def reclaim(path, observed, now):
    with closing(sqlite3.connect(path)) as db, db:
        row = db.execute("""UPDATE job SET generation=generation+1, deadline=?
            WHERE id=1 AND total IS NULL AND generation=? AND deadline<=?
              AND generation<2 RETURNING generation, checkpoint""",
                         (now + 10, observed, now)).fetchone()
        if row and row[1] is not None and row[1] != CHECKPOINT:
            raise ValueError("corrupt checkpoint")
        return row


def renew(path, generation, now):
    with closing(sqlite3.connect(path)) as db, db:
        return db.execute("""UPDATE job SET deadline=max(deadline, ?)
            WHERE id=1 AND total IS NULL AND generation=? AND deadline>?""",
                          (now + 10, generation, now)).rowcount == 1


def publish(path, generation, now, *, checkpoint=None, total=None):
    """Only this coordinator can publish. The worker gets no database handle."""
    if (checkpoint is None) == (total is None):
        raise ValueError("supply exactly one output")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current, deadline, saved, result = db.execute("SELECT * FROM job WHERE id=1").fetchone()[1:]
        if generation != current:
            return "stale"
        if result is not None:
            if type(total) is int and total == result:
                return "receipt"
            return "conflict"
        if now >= deadline:
            return "expired"
        if checkpoint is not None:
            if type(checkpoint) is not int or checkpoint != CHECKPOINT:
                return "conflict"
            if saved is not None:
                return "receipt" if saved == checkpoint else "conflict"
            db.execute("UPDATE job SET checkpoint=? WHERE id=1", (checkpoint,))
            return "saved"
        if saved != CHECKPOINT or type(total) is not int or total != TOTAL:
            return "conflict"
        db.execute("UPDATE job SET total=? WHERE id=1", (total,))
        return "accepted"


@contextmanager
def worker(saved):
    with TemporaryDirectory() as root:
        command = [sys.executable, "-I", str(Path(__file__).resolve()), "worker", json.dumps(saved)]
        with subprocess.Popen(command, cwd=root, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True) as proc:
            try:
                yield proc
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()


def finish(proc):
    output, _ = proc.communicate("continue\n", timeout=5)
    if proc.returncode:
        raise RuntimeError("worker failed")
    return int(output)


def replay(root):
    path = Path(root, "ledger.sqlite")
    initialize(path)
    with worker(None) as old:
        checkpoint = int(old.stdout.readline())
        if publish(path, 1, 2, checkpoint=checkpoint) != "saved":
            raise ValueError("missing checkpoint")
        # Simulate a lost heartbeat while the old subprocess waits at a barrier.
        if reclaim(path, 1, 9) is not None:
            raise ValueError("premature takeover")
        barrier = Barrier(2)

        def race(_):
            barrier.wait(timeout=5)
            return reclaim(path, 1, 10)

        with ThreadPoolExecutor(2) as pool:
            winners = [r for r in pool.map(race, range(2)) if r is not None]
        if winners != [(2, CHECKPOINT)] or renew(path, 1, 11):
            raise ValueError("incorrect owner")
        with worker(winners[0][1]) as new:
            if new.stdout.readline().strip() != "resumed" or old.poll() is not None:
                raise RuntimeError("expected overlapping workers")
            late = finish(old)
            if publish(path, 1, 12, checkpoint=checkpoint) != "stale":
                raise ValueError("accepted stale checkpoint")
            if publish(path, 1, 12, total=late) != "stale":
                raise ValueError("accepted stale result")
            result = finish(new)
            if publish(path, 2, 13, total=result) != "accepted":
                raise ValueError("replacement failed")
    # Simulate losing the response after commit.
    if publish(path, 2, 22, total=result) != "receipt":
        raise ValueError("lost receipt")
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT generation, checkpoint, total FROM job").fetchall()


def cost(retries, resumed):
    # One 40-second preparation and a 20-second final step per original job.
    active = 100 * 60 + retries * (20 if resumed else 60)
    warm = (100 + retries) * 5
    return (active * .0525 + warm * .01875) / 3600 / 100


if __name__ == "__main__":
    if sys.argv[1:2] == ["worker"]:
        saved = json.loads(sys.argv[2])
        value = sum(INPUTS) if saved is None else saved
        print(value if saved is None else "resumed", flush=True)
        if input() == "continue":
            print(value - 100)
    else:
        with TemporaryDirectory() as root:
            if replay(root) != [(2, 1200, 1100)]:
                raise ValueError("incorrect ledger")
        print("PASS two live workers, one takeover, one accepted total of 1100 cents")
        print("modeled credits per completed job")
        for label, retries, resumed in (("no retry", 0, False), ("resume", 10, True),
                                        ("restart", 10, False)):
            print(label, f"{cost(retries, resumed):.9f}")
