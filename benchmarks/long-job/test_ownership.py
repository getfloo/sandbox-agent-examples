import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import ownership as o


class Ownership(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.db = Path(root.name, "job.sqlite")
        o.initialize(self.db)

    def test_real_overlap(self):
        self.assertEqual(o.replay(self.db.parent), [(2, 1200, 1100)])

    def test_renewal_blocks_takeover(self):
        self.assertTrue(o.renew(self.db, 1, 9))
        self.assertIsNone(o.reclaim(self.db, 1, 10))
        self.assertFalse(o.renew(self.db, 1, 19))
        self.assertEqual(o.publish(self.db, 1, 19, checkpoint=1200), "expired")
        self.assertEqual(o.reclaim(self.db, 1, 19), (2, None))
        self.assertIsNone(o.reclaim(self.db, 2, 30))

    def test_late_and_changed_results(self):
        self.assertEqual(o.publish(self.db, 1, 1, total=1100), "conflict")
        self.assertEqual(o.publish(self.db, 1, 2, checkpoint=1200), "saved")
        self.assertEqual(o.publish(self.db, 1, 3, checkpoint=1200), "receipt")
        self.assertEqual(o.reclaim(self.db, 1, 10), (2, 1200))
        self.assertEqual(o.publish(self.db, 2, 11, total=1100), "accepted")
        self.assertEqual(o.publish(self.db, 1, 12, total=1100), "stale")
        self.assertEqual(o.publish(self.db, 2, 13, total=1101), "conflict")
        self.assertEqual(o.publish(self.db, 2, 21, total=1100), "receipt")
        self.assertIsNone(o.reclaim(self.db, 2, 30))

    def test_bad_checkpoint_rolls_back(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE job SET checkpoint=1199")
        with self.assertRaises(ValueError):
            o.reclaim(self.db, 1, 10)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT generation FROM job").fetchone(), (1,))

    def test_retry_usage(self):
        self.assertLess(o.cost(0, False), o.cost(10, True))
        self.assertAlmostEqual(o.cost(10, False) - o.cost(10, True), 4 * .0525 / 3600)
