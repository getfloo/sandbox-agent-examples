from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

import retry_tree as retry


class Claims(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        retry.initialize(self.root)

    def test_two_deliveries_claim_one_attempt(self):
        start = Barrier(2, timeout=10)

        def claim(_):
            with closing(sqlite3.connect(self.root / "control.db")) as db:
                start.wait()
                return retry.reserve(db, retry.INPUT, retry.SLOTS)

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertCountEqual(list(workers.map(claim, range(2))), [("start", 1), ("active", 1)])

    def test_unknown_budget_stops_before_claim(self):
        with closing(sqlite3.connect(self.root / "control.db")) as db:
            self.assertEqual(retry.reserve(db, retry.INPUT, None), ("insufficient", 1))
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone(), (0,))

    def test_sample_is_bounded(self):
        with self.assertRaises(ValueError):
            retry.sample(self.root, count=500_000)
