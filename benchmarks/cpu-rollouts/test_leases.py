from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from leases import cancel, claim, finish, recover, replay, setup
from rollout import execute


class Leases(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'jobs.db'
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        setup(self.db, [0, 1])

    def test_reopen(self):
        replay()

    def test_expiry_boundary_and_exhaustion(self):
        db = self.db
        first = claim(db, 0, 3)
        self.assertFalse(recover(db, 0, first, 12, stopped=True))
        self.assertFalse(finish(db, 0, first, 13, execute(0)))
        self.assertTrue(recover(db, 0, first, 13, stopped=True))
        second = claim(db, 0, 14)
        self.assertEqual(second, 2)
        self.assertFalse(recover(db, 0, first, 25, stopped=True))
        self.assertTrue(recover(db, 0, second, 25, stopped=True))
        self.assertIsNone(claim(db, 0, 26))
        self.assertEqual(db.execute("SELECT state, reward FROM jobs WHERE episode=0").fetchone(),
                         ('exhausted', None))

    def test_invalid_result_and_replay(self):
        db = self.db
        current = claim(db, 0, 5)
        with self.assertRaises(ValueError):
            finish(db, 0, current, 6, execute(1))
        self.assertTrue(finish(db, 0, current, 7, execute(0)))
        self.assertFalse(finish(db, 0, current, 8, execute(0)))
        self.assertFalse(cancel(db, 0))
        self.assertIsNone(claim(db, 0, 9))

    def test_two_reclaimers(self):
        first = claim(self.db, 1, 0)
        gate = Barrier(2)
        def retry(_):
            with closing(sqlite3.connect(self.path)) as conn:
                gate.wait(timeout=10)
                if recover(conn, 1, first, 11, stopped=True):
                    return claim(conn, 1, 11)
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(retry, range(2))), [None, 2])

    def test_cancel_or_complete(self):
        token = claim(self.db, 0, 0)
        gate = Barrier(2)
        output = execute(0)
        def race(action):
            with closing(sqlite3.connect(self.path)) as conn:
                gate.wait(timeout=10)
                return cancel(conn, 0) if action == 'cancel' else finish(conn, 0, token, 1, output)
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(race, ['cancel', 'finish']))
        self.assertCountEqual(result, [True, False])
        self.assertEqual(self.db.execute("SELECT state,reward FROM jobs WHERE episode=0").fetchone(),
                         ('cancelled', None) if result[0] else ('done', 1))
