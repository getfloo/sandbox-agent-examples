from decimal import Decimal
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import regrade


class SavedBatch(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        regrade.initialize(self.db)
        regrade.collect(self.db, self.root)
        self.assertEqual(regrade.grade(self.db, self.root, 'membership-v1'), (10, 10))

    def score_again(self):
        with patch.object(regrade, 'execute', side_effect=AssertionError("regenerated")):
            return regrade.grade(self.db, self.root, 'order-v2')

    def test_idempotent_regrade(self):
        for _ in range(2):
            self.assertEqual(self.score_again(), (10, 9))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM scores').fetchone(), (20,))
        self.assertEqual(self.db.execute('SELECT reward FROM scores WHERE episode=7 ORDER BY grader').fetchall(),
                         [(1,), (0,)])

    def test_changed_last_output_rolls_back(self):
        (self.root / '9.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'changed output'):
            self.score_again()
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM scores').fetchone(), (10,))

    def test_missing_file(self):
        (self.root / '9.json').unlink()
        with self.assertRaises(FileNotFoundError):
            self.score_again()
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM scores').fetchone(), (10,))

    def test_changed_seed(self):
        with self.db:
            self.db.execute("UPDATE source SET seed=1 WHERE episode=9")
        with self.assertRaisesRegex(ValueError, 'different run'):
            self.score_again()

    def test_conflicting_grade(self):
        self.score_again()
        with self.db:
            self.db.execute("UPDATE scores SET reward=1 WHERE grader='order-v2' AND episode=7")
        with self.assertRaisesRegex(ValueError, 'conflicting grade'):
            self.score_again()


class Cost(unittest.TestCase):
    def test_extra_read_time(self):
        saved, rerun = regrade.second_pass()
        self.assertEqual((rerun-saved).quantize(Decimal('0.0001')), Decimal('0.4375'))
        for read in (29, 30, 31):
            saved, rerun = regrade.second_pass(retrieval_seconds=read)
            self.assertEqual(saved < rerun, read < 30)
            self.assertEqual(saved == rerun, read == 30)
