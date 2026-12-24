"""A revision is visible as a unit. Only disposable working copies can expire."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
from uuid import uuid4

from regrade import EPISODES, collect, grade, initialize, score

OLD, NEW = "membership-v1", "order-v2"


@contextmanager
def write(root):
    db = sqlite3.connect(root / "ledger.db", timeout=5)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def manifest(db):
    rows = db.execute("SELECT * FROM source ORDER BY episode").fetchall()
    if tuple(r[0] for r in rows) != EPISODES:
        raise ValueError("missing source")
    return sha256(json.dumps(rows).encode()).hexdigest()


def setup(root):
    archive = root / "archive"
    archive.mkdir()
    with write(root) as db:
        initialize(db)
        collect(db, archive)
        grade(db, archive, OLD)
        shutil.copytree(archive, root / "cache")
        db.executescript("""
            CREATE TABLE batch(visible TEXT, pending INTEGER, retired INTEGER, snapshot TEXT);
            CREATE TABLE readers(token TEXT PRIMARY KEY);
        """)
        db.execute("INSERT INTO batch VALUES(?,0,0,?)", (OLD, manifest(db)))


def check_snapshot(db):
    if manifest(db) != db.execute("SELECT snapshot FROM batch").fetchone()[0]:
        raise ValueError("different input batch")


def start(root):
    with write(root) as db:
        check_snapshot(db)
        if not db.execute("UPDATE batch SET pending=1 WHERE visible=? AND retired=0",
                          (OLD,)).rowcount:
            raise ValueError("batch unavailable")


def missing(root):
    with write(root) as db:
        return [r[0] for r in db.execute("""SELECT episode FROM source EXCEPT
            SELECT episode FROM scores WHERE grader=? ORDER BY episode""", (NEW,))]


def stage(root, episode, after_pin=lambda: None, *, reader_token=None):
    token = reader_token or uuid4().hex
    with write(root) as db:
        if not db.execute("SELECT 1 FROM batch WHERE pending AND NOT retired").fetchone():
            raise ValueError("batch unavailable")
        check_snapshot(db)
        expected, = db.execute("SELECT digest FROM source WHERE episode=?", (episode,)).fetchone()
        db.execute("INSERT INTO readers VALUES(?)", (token,))
    try:
        # No database lock during the file read or grading.
        after_pin()
        blob = (root / "cache" / f"{episode}.json").read_bytes()
        if sha256(blob).hexdigest() != expected:
            raise ValueError("changed output")
        reward = score(episode, json.loads(blob))
        with write(root) as db:
            check_snapshot(db)
            previous = db.execute("SELECT reward,digest FROM scores WHERE episode=? AND grader=?",
                                  (episode, NEW)).fetchone()
            if previous is not None:
                if previous != (reward, expected):
                    raise ValueError("conflicting score")
                return False
            if not db.execute("SELECT 1 FROM batch WHERE pending AND NOT retired").fetchone():
                raise ValueError("closed batch")
            db.execute("INSERT INTO scores VALUES(?,?,?,?)", (episode, NEW, reward, expected))
            return True
    finally:
        with write(root) as db:
            db.execute("DELETE FROM readers WHERE token=?", (token,))


def publish(root):
    with write(root) as db:
        check_snapshot(db)
        if db.execute("SELECT visible FROM batch").fetchone()[0] == NEW:
            return False
        matched, = db.execute("""SELECT COUNT(*) FROM scores JOIN source USING(episode,digest)
                                  WHERE grader=? AND reward IN (0,1)""", (NEW,)).fetchone()
        if matched != len(EPISODES):
            raise ValueError("incomplete revision")
        if not db.execute("UPDATE batch SET visible=?, pending=0 WHERE pending AND NOT retired",
                          (NEW,)).rowcount:
            raise ValueError("closed batch")
        return True


def visible(root):
    with closing(sqlite3.connect(root / "ledger.db")) as db:
        return db.execute("""SELECT visible, COUNT(*), SUM(reward)
            FROM batch JOIN scores ON visible=grader GROUP BY visible""").fetchone()


def cleanup(root):
    # First close admission, then remove only the scratch copies. Never reuse this path.
    with write(root) as db:
        if not db.execute("""UPDATE batch SET retired=1
              WHERE pending=0 AND NOT EXISTS (SELECT 1 FROM readers)""").rowcount:
            return False
    for episode in EPISODES:
        (root / "cache" / f"{episode}.json").unlink(missing_ok=True)
    return True


def cost(mib, generate=30):
    # 1,000 accepted scores. Ten full attempts dropped before committing.
    starts = 1010
    def vm(busy):
        return starts * (busy * 0.0525 + 5 * 0.01875) / 3600
    retained = 1000 * mib / 1024 * 0.0334 + 0.00835 + starts * 0.000668 / 1000
    return (vm(3) + retained) / 1000, vm(generate + 2) / 1000


def replay(root):
    start(root)
    # An interrupted pass saved eight scores. A duplicate arrives after a lost reply.
    for episode in EPISODES[:-2]:
        stage(root, episode)
    if stage(root, 0) or missing(root) != [8, 9] or visible(root) != (OLD, 10, 10):
        raise AssertionError("bad checkpoint")
    pinned = Barrier(3, timeout=10)
    resume = Barrier(3, timeout=10)

    def wait():
        pinned.wait()
        resume.wait()

    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(stage, root, i, wait) for i in missing(root)]
        pinned.wait()
        blocked = not cleanup(root)
        resume.wait()
        saved = [job.result() for job in jobs]
    if not blocked or not all(saved) or visible(root) != (OLD, 10, 10):
        raise AssertionError("lost cache or early publication")
    if not publish(root) or publish(root) or visible(root) != (NEW, 10, 9):
        raise AssertionError("incorrect publication")
    if not cleanup(root) or any((root / "cache").iterdir()):
        raise AssertionError("cache still in use")
    with closing(sqlite3.connect(root / "ledger.db")) as db:
        if grade(db, root / "archive", NEW) != (10, 9):
            raise AssertionError("archive mismatch")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        setup(Path(tmp))
        replay(Path(tmp))
    print("PASS 10/10 -> 9/10, two missing scores resumed, archive intact")
    for size in (1, 16):
        saved, rerun = cost(size)
        print(f"{size} MiB: {saved:.8f} regrade, {rerun:.8f} regenerate (modeled credits/score)")
    print(f"120s total: {cost(16, 118)[1]:.8f} regenerate (modeled credits/score)")
