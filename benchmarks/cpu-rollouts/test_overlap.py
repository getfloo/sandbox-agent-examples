from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
import sqlite3
import tempfile
import unittest

from overlap import completed, estimate, merge, shard, start


class Overlap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first, cls.retry, cls.missing = map(shard, ("first", "retry", "missing"))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name, "run.db")
        start(self.db)

    def check(self):
        rows = completed(self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][:3], ("trial-1", 12, 11))
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT episode FROM results WHERE reward=0").fetchall(),
                             [(7,)])
        return rows

    def test_missing_only_matches_retry_and_lost_ack(self):
        self.assertEqual(merge(self.db, self.first), 8)
        self.assertEqual(completed(self.db), [])
        self.assertEqual(merge(self.db, self.retry), 4)
        self.assertEqual(merge(self.db, self.retry), 0)
        full = self.check()
        other = self.db.with_name("control.db")
        start(other)
        merge(other, self.first)
        self.assertEqual(merge(other, self.missing), 4)
        self.assertEqual(full, completed(other))

    def test_concurrent_claims(self):
        with ThreadPoolExecutor(3) as pool:
            counts = list(pool.map(lambda batch: merge(self.db, batch),
                                   (self.first, self.retry, self.retry)))
        self.assertEqual(sum(counts), 12)
        self.check()

    def test_conflicting_zero_rolls_back_earlier_new_episodes(self):
        merge(self.db, self.retry)
        bad = deepcopy(self.first)
        # Episode 7 still scores zero, but this is a different ordering.
        values = bad["rows"][-1]["values"]
        values[0], values[1] = values[1], values[0]
        with self.assertRaisesRegex(ValueError, "conflicting episode"):
            merge(self.db, bad)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM results").fetchone(), (6,))
            self.assertEqual(db.execute("SELECT name FROM receipts").fetchall(), [("retry",)])
        self.assertEqual(completed(self.db), [])
        self.assertEqual(merge(self.db, self.first), 6)
        self.check()

    def test_stale_or_malformed_response(self):
        for i in range(4):
            bad = deepcopy(self.retry)
            bad["version"][i] = "stale"
            with self.assertRaises(ValueError):
                merge(self.db, bad)
        for rows in [self.first["rows"][:-1], self.first["rows"][:1] * 8]:
            with self.assertRaises(ValueError):
                merge(self.db, dict(self.first, rows=rows))
        self.assertEqual(completed(self.db), [])
        self.assertEqual(merge(self.db, self.first), 8)

    def test_result_and_completion_commit_together(self):
        merge(self.db, self.first)
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TRIGGER fail BEFORE INSERT ON completion BEGIN SELECT RAISE(ABORT,'stop'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            merge(self.db, self.retry)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM results").fetchone(), (8,))
            db.execute("DROP TRIGGER fail")
        self.assertEqual(merge(self.db, self.retry), 4)
        self.check()

    def test_model_charges_extra_compute_once_per_attempt(self):
        self.assertEqual(round(estimate(14), 9), D("0.000716744"))
        self.assertEqual(round(estimate(12), 9), D("0.000639487"))
        self.assertAlmostEqual((estimate(14) - estimate(12)) * 12 * 3600,
                               2 * (30 * D("0.0525") + 5 * D("0.01875")))
