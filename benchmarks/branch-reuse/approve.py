"""App-owned artifact receipts, two SQLite connections and a synthetic lease clock."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest


def digest(data):
    return sha256(data).hexdigest()


@contextmanager
def transaction(path):
    with closing(sqlite3.connect(path, isolation_level=None, timeout=5)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            db.rollback()
            raise
        else:
            db.commit()


def approve(path, actor, owner, revision, attempt, now, interrupt=False):
    # The real controller gets actor from the signed-in session and time from the database.
    if actor != owner:
        raise PermissionError
    with transaction(path) as db:
        row = db.execute("SELECT revision, current_attempt, expected FROM reviews WHERE owner=?",
                         (owner,)).fetchone()
        if row is None or row[:2] != (revision, attempt):
            return "superseded"
        key = owner, revision
        prior = db.execute("SELECT attempt FROM receipts WHERE owner=? AND revision=?", key).fetchone()
        if prior:
            return "replayed" if prior == (attempt,) else "superseded"
        staged = db.execute("SELECT expires, body FROM uploads WHERE owner=? AND attempt=?",
                            (owner, attempt)).fetchone()
        if not staged or now >= staged[0]:
            return "expired"
        if digest(staged[1]) != row[2]:
            return "wrong bytes"
        db.execute("INSERT INTO receipts VALUES (?,?,?,?,?)",
                   (*key, attempt, row[2], staged[1]))
        if interrupt:
            raise InterruptedError
        db.execute("DELETE FROM uploads WHERE owner=? AND attempt=?", (owner, attempt))
        return "accepted"


def download(path, actor, owner, revision):
    if actor != owner:
        raise PermissionError
    with transaction(path) as db:
        row = db.execute("SELECT expected,body FROM receipts WHERE owner=? AND revision=?",
                         (owner, revision)).fetchone()
        if not row or digest(row[1]) != row[0]:
            raise ValueError("unverified")
        return row[1]


def sweep(path, owner, now):
    # Temporary bytes live in the database for this example. Published bytes are separate.
    with transaction(path) as db:
        return db.execute("DELETE FROM uploads WHERE owner=? AND expires<=?", (owner, now)).rowcount


class Approval(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "receipts.sqlite"
        with transaction(self.path) as db:
            db.execute("""CREATE TABLE reviews(owner TEXT PRIMARY KEY, revision INTEGER,
                        current_attempt INTEGER, expected TEXT)""")
            db.execute("""CREATE TABLE uploads(owner TEXT, attempt INTEGER, expires INTEGER,
                        body BLOB, PRIMARY KEY(owner,attempt))""")
            db.execute("""CREATE TABLE receipts(owner TEXT, revision INTEGER, attempt INTEGER,
                        expected TEXT, body BLOB, PRIMARY KEY(owner,revision))""")
            for owner in ["north", "south"]:
                blob = f"{owner} approved test output".encode()
                db.execute("INSERT INTO reviews VALUES (?,2,7,?)", (owner, digest(blob)))
                db.execute("INSERT INTO uploads VALUES (?,7,10,?)", (owner, blob))

    def test_concurrent_continuations(self):
        ready = Barrier(2)
        def resume(_):
            ready.wait(timeout=5)
            return approve(self.path, "north", "north", 2, 7, 9)
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(resume, range(2))), ["accepted", "replayed"])
        self.assertEqual(approve(self.path, "north", "north", 2, 7, 12), "replayed")
        with transaction(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM receipts").fetchone(), (1,))

    def test_expired_replacement_and_revision(self):
        self.assertEqual(approve(self.path, "north", "north", 2, 7, 10), "expired")
        with transaction(self.path) as db:
            db.execute("UPDATE reviews SET current_attempt=8 WHERE owner='north'")
            db.execute("INSERT INTO uploads VALUES ('north',8,20,?)", (b"north approved test output",))
        self.assertEqual(approve(self.path, "north", "north", 2, 7, 11), "superseded")
        self.assertEqual(approve(self.path, "north", "north", 1, 8, 11), "superseded")
        self.assertEqual(sweep(self.path, "north", 11), 1)
        self.assertEqual(approve(self.path, "north", "north", 2, 8, 12), "accepted")

    def test_owner_and_changed_bytes(self):
        with self.assertRaises(PermissionError):
            approve(self.path, "south", "north", 2, 7, 5)
        self.assertEqual(approve(self.path, "north", "north", 2, 7, 6), "accepted")
        with self.assertRaises(PermissionError):
            download(self.path, "south", "north", 2)
        with transaction(self.path) as db:
            db.execute("UPDATE uploads SET body=? WHERE owner='south'", (b"swapped",))
        self.assertEqual(approve(self.path, "south", "south", 2, 7, 6), "wrong bytes")
        self.assertEqual(download(self.path, "north", "north", 2), b"north approved test output")

    def test_rollback_then_cleanup(self):
        with self.assertRaises(InterruptedError):
            approve(self.path, "north", "north", 2, 7, 8, interrupt=True)
        with self.assertRaises(ValueError):
            download(self.path, "north", "north", 2)
        self.assertEqual(sweep(self.path, "north", 9), 0)
        self.assertEqual(sweep(self.path, "north", 10), 1)
        self.assertEqual(sweep(self.path, "north", 10), 0)
        self.assertEqual(sweep(self.path, "south", 10), 1)

    def test_finished_files_survive_cleanup(self):
        self.assertEqual(approve(self.path, "north", "north", 2, 7, 1), "accepted")
        self.assertEqual(sweep(self.path, "north", 100), 0)
        self.assertEqual(download(self.path, "north", "north", 2),
                         b"north approved test output")


if __name__ == "__main__":
    unittest.main(verbosity=2)
