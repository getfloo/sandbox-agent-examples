"""Local dispatcher admission and duplicate delivery checks."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from replay import JOB, EXPECTED, approve, deliver, digest, permission, prepare


class Dispatch(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = Path(temp.name) / 'app.db'
        self.target = Path(temp.name) / 'destination.db'
        self.db = sqlite3.connect(self.app)
        self.addCleanup(self.db.close)
        prepare(self.db, 'analyst', JOB, EXPECTED)
        permission(self.db, 'dispatcher', JOB, True)
        approve(self.db, 'reviewer', JOB, 1, digest(EXPECTED))

    def attempt(self, gate=None, interrupt=False):
        with closing(sqlite3.connect(self.app)) as db, closing(sqlite3.connect(self.target)) as target:
            if gate:
                gate.wait(timeout=10)
            return deliver(db, target, 'dispatcher', JOB, 1, interrupt)

    def race(self):
        gate = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as workers:
            futures = [workers.submit(self.attempt, gate) for _ in range(2)]
            return sorted(f.result(timeout=15) for f in futures)

    def verify_one(self):
        with closing(sqlite3.connect(self.target)) as target:
            self.assertEqual(target.execute('SELECT * FROM receipts').fetchall(), [(*JOB, 1, EXPECTED)])
        self.assertEqual(self.db.execute('SELECT done FROM reports').fetchone(), (1,))

    def test_revoked_between_review_and_execution(self):
        permission(self.db, 'dispatcher', JOB, False)
        permission(self.db, 'dispatcher', ('north', 'week-8'), True)
        with self.assertRaisesRegex(PermissionError, 'dispatch grant'):
            self.attempt()
        with closing(sqlite3.connect(self.target)) as target:
            self.assertEqual(target.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(), [])
        self.assertEqual(self.db.execute('SELECT done FROM reports').fetchone(), (0,))

    def test_revoked_before_reconciliation(self):
        with self.assertRaises(SystemExit):
            self.attempt(interrupt=True)
        permission(self.db, 'dispatcher', JOB, False)
        with self.assertRaises(PermissionError):
            self.attempt()
        self.assertEqual(self.db.execute('SELECT done FROM reports').fetchone(), (0,))
        permission(self.db, 'dispatcher', JOB, True)
        self.assertEqual(self.attempt(), 'reconciled')
        self.verify_one()

    def test_concurrent_deliveries(self):
        self.assertEqual(self.race(), ['complete', 'delivered'])
        self.verify_one()

    def test_concurrent_retries_after_lost_ack(self):
        with self.assertRaises(SystemExit):
            self.attempt(interrupt=True)
        self.assertEqual(self.race(), ['complete', 'reconciled'])
        self.verify_one()
