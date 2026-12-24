import sqlite3
import unittest

import checkpoints as c


class Checkpoints(unittest.TestCase):
    def test_lost_response(self):
        for interval in (1, 2, 4):
            self.assertEqual(c.recover(interval, True),
                             (7, 24 + interval, 24 // interval + 1, list(range(8 - interval, 8))))

    def test_verified_only(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE grades(id INTEGER PRIMARY KEY, score INTEGER NOT NULL)")
        with self.assertRaises(ValueError):
            c.commit(db, [0, 1], "[[0, 1500], [1, 999]]")
        self.assertEqual(c.missing(db, [0, 1]), [0, 1])
        c.commit(db, [1], "[[1, 1000]]")
        with self.assertRaises(sqlite3.IntegrityError):
            c.commit(db, [0, 1], "[[0, 1500], [1, 1000]]")
        self.assertEqual(c.missing(db, [0, 1]), [0])
        db.execute("UPDATE grades SET score=0")
        with self.assertRaises(ValueError):
            c.missing(db, [0, 1])

    def test_break_even(self):
        rows = [(7, 25, 25, []), (7, 26, 13, []), (7, 28, 7, [])]
        def times(overhead):
            return [c.model(row, overhead)[0] for row in rows]
        self.assertEqual(times(1), [782, 800, 854])
        self.assertEqual(times(2.5)[:2], [819.5, 819.5])
        self.assertEqual(times(10)[1:], [917, 917])
        self.assertEqual(times(0), [757, 787, 847])
