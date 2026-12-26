"""Pause one fixed batch and reopen it without reviving old work. Local only."""
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from rollout import execute, score

# One file per immutable experiment. One scoped, trusted coordinator API.
SCHEMA = """
CREATE TABLE batch(epoch INTEGER, paused INTEGER);
INSERT INTO batch VALUES (1, 0);
CREATE TABLE job(id INTEGER PRIMARY KEY, active INTEGER, last_epoch INTEGER DEFAULT 0, starts INTEGER DEFAULT 0, reward INTEGER);
INSERT INTO job(id) VALUES (7), (8), (9);
"""


def claim(db, epoch, episode):
    with db:
        return db.execute("""
            UPDATE job SET active=?1, last_epoch=?1, starts=starts+1
            WHERE id=?2 AND last_epoch<?1 AND active IS NULL AND reward IS NULL AND starts<2
            AND EXISTS(SELECT 1 FROM batch WHERE epoch=?1 AND paused=0)
        """, (epoch, episode)).rowcount == 1


def finish(db, epoch, episode, output):
    reward = score(episode, output)
    with db:
        return db.execute("""
            UPDATE job SET reward=? WHERE id=? AND active=? AND reward IS NULL
            AND EXISTS(SELECT 1 FROM batch WHERE epoch=? AND paused=0)
        """, (reward, episode, epoch, epoch)).rowcount == 1


def retired(db, epoch, episode):
    # Only the trusted controller calls this after confirming teardown
    # of this exact attempt. A timeout or lost reply is insufficient.
    with db:
        return db.execute("UPDATE job SET active=NULL WHERE id=? AND active=?",
                          (episode, epoch)).rowcount == 1


def pause(db, epoch):
    with db:
        return db.execute("UPDATE batch SET paused=1 WHERE epoch=? AND paused=0",
                          (epoch,)).rowcount == 1


def resume(db, epoch):
    with db:
        return db.execute("""
            UPDATE batch SET paused=0, epoch=epoch+1 WHERE epoch=? AND paused=1
            AND NOT EXISTS(SELECT 1 FROM job WHERE active IS NOT NULL)
        """, (epoch,)).rowcount == 1


class Pause(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "batch.sqlite"
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA)
            self.assertTrue(claim(db, 1, 7))
            self.assertTrue(finish(db, 1, 7, execute(7)))
            self.assertTrue(retired(db, 1, 7))
            self.assertTrue(claim(db, 1, 8))
            self.late = execute(8)
            self.assertTrue(pause(db, 1))

    def test_delayed_messages_after_resume(self):
        with closing(sqlite3.connect(self.path)) as db:
            self.assertFalse(claim(db, 1, 9))
            self.assertFalse(finish(db, 1, 8, self.late))
            self.assertFalse(resume(db, 1))
            self.assertTrue(retired(db, 1, 8))
            self.assertTrue(resume(db, 1))
            self.assertFalse(claim(db, 1, 9))  # old queue message
            self.assertFalse(pause(db, 1))  # old Stop button
            self.assertFalse(claim(db, 2, 7))  # zero already committed
            self.assertEqual(db.execute("SELECT count(reward),count(*) FROM job").fetchone(), (1, 3))
            for episode in (8, 9):
                self.assertTrue(claim(db, 2, episode))
                self.assertFalse(retired(db, 1, episode))
                self.assertFalse(finish(db, 1, 8, self.late))
                result = execute(episode)
                self.assertTrue(finish(db, 2, episode, result))
                self.assertFalse(finish(db, 2, episode, result))
                self.assertTrue(retired(db, 2, episode))
            rows = db.execute("SELECT id,starts,reward FROM job ORDER BY id").fetchall()
            self.assertEqual(rows, [(7, 1, 0), (8, 2, 1), (9, 1, 1)])
            print("4 starts, 3/3 graded, reward 2/3, zero retained")

    def test_two_controllers_resume_once(self):
        with closing(sqlite3.connect(self.path)) as db:
            self.assertTrue(retired(db, 1, 8))
        barrier = Barrier(2)

        def restart(_):
            with closing(sqlite3.connect(self.path)) as db:
                barrier.wait(timeout=5)
                return resume(db, 1)

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(restart, range(2))), [False, True])

    def test_duplicate_claim_after_retirement(self):
        with closing(sqlite3.connect(self.path)) as db:
            self.assertTrue(retired(db, 1, 8))
            self.assertTrue(resume(db, 1))
            self.assertTrue(claim(db, 2, 9))
            self.assertTrue(retired(db, 2, 9))
            self.assertFalse(claim(db, 2, 9))
            self.assertFalse(finish(db, 2, 9, execute(9)))

    def test_second_stop_exhausts_only_interrupted_episode(self):
        with closing(sqlite3.connect(self.path)) as db:
            self.assertTrue(retired(db, 1, 8))
            self.assertTrue(resume(db, 1))
            self.assertTrue(claim(db, 2, 8))
            self.assertTrue(pause(db, 2))
            self.assertTrue(retired(db, 2, 8))
            self.assertTrue(resume(db, 2))
            self.assertFalse(claim(db, 3, 8))
            self.assertTrue(claim(db, 3, 9))
            self.assertIsNone(db.execute("SELECT reward FROM job WHERE id=8").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
