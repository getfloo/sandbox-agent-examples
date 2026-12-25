import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import cache_race as c


class ConcurrentReplacement(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def pair(self):
        base = c.start(self.root)
        return [c.prepare(self.root, owner, base) for owner in ("a", "b")]

    def test_a_late(self):
        self.assertEqual(c.race(self.root, "b").image, "im-b")

    def test_b_late(self):
        self.assertEqual(c.race(self.root, "a").image, "im-a")

    def test_open_race(self):
        self.assertIn(c.race(self.root).image, ("im-a", "im-b"))

    def test_same_image_id_returns_in_a_later_generation(self):
        a, b = self.pair()
        with c.connect(self.root) as db, db:
            db.execute("UPDATE cache SET generation=generation+2")
        self.assertEqual(c.publish(self.root, a), "lost")
        self.assertEqual(c.reconcile(self.root, a)[1], replace(b.base, generation=9))

    def test_digest_changed_after_dispatch(self):
        a, _ = self.pair()
        with c.connect(self.root) as db, db:
            db.execute("UPDATE cache SET digest=?", (c.sha(b"new build"),))
        self.assertEqual(c.publish(self.root, a), "lost")

    def test_unverified_copy_cannot_win(self):
        a, b = self.pair()
        (self.root / a.scratch).write_bytes(b"stale")
        with self.assertRaisesRegex(ValueError, "artifact changed"):
            c.publish(self.root, a)
        self.assertEqual(c.publish(self.root, b), "won")
        with self.assertRaisesRegex(RuntimeError, "unresolved"):
            c.reconcile(self.root, a)

    def test_lost_commit_reply_then_another_refresh(self):
        a, b = self.pair()
        with self.assertRaises(TimeoutError):
            c.publish(self.root, a, lose_reply=True)
        self.assertEqual(c.publish(self.root, b), "lost")
        outcome, selected = c.reconcile(self.root, a)
        self.assertEqual((outcome, selected.image), ("won", "im-a"))
        later = c.prepare(self.root, "c", selected)
        self.assertEqual(c.publish(self.root, later), "won")
        c.cleanup(self.root, a.owner, a)
        self.assertEqual(c.publish(self.root, a), "won")  # original receipt, no second update
        self.assertEqual(c.reconcile(self.root, a), ("won", replace(selected, generation=9, image="im-c")))

    def test_lost_loser_reply_never_removes_winner(self):
        a, b = self.pair()
        c.publish(self.root, a)
        with self.assertRaises(TimeoutError):
            c.publish(self.root, b, lose_reply=True)
        self.assertEqual(c.reconcile(self.root, b)[0], "lost")
        for _ in range(2):
            c.cleanup(self.root, b.owner, b)
        self.assertFalse((self.root / b.scratch).exists())
        for name in [a.scratch, a.candidate, b.candidate]:
            self.assertTrue((self.root / name).exists())

    def test_unconfirmed_commit_blocks_cleanup(self):
        a, b = self.pair()
        c.publish(self.root, b)
        with self.assertRaisesRegex(RuntimeError, "unresolved"):
            c.cleanup(self.root, a.owner, a)
        self.assertTrue((self.root / a.scratch).exists())

    def test_read_outage_blocks_cleanup(self):
        a, _ = self.pair()
        c.publish(self.root, a)
        with patch.object(c, "connect", side_effect=c.sqlite3.OperationalError("offline")):
            with self.assertRaises(c.sqlite3.OperationalError):
                c.cleanup(self.root, a.owner, a)
        self.assertTrue((self.root / a.scratch).exists())

    def test_owner_cannot_swap_handles_or_candidates(self):
        a, b = self.pair()
        c.publish(self.root, a)
        c.publish(self.root, b)
        with self.assertRaises(PermissionError):
            c.cleanup(self.root, b.owner, a)
        with self.assertRaises(ValueError):
            c.cleanup(self.root, b.owner, replace(b, scratch=a.scratch))
        with self.assertRaises(ValueError):
            c.publish(self.root, replace(b, candidate=a.candidate))
        self.assertTrue((self.root / a.scratch).exists())

    def test_missing_or_changed_winner_stops_consumer(self):
        a, b = self.pair()
        c.publish(self.root, a)
        c.publish(self.root, b)
        _, record = c.reconcile(self.root, b)
        path = self.root / record.image
        path.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "selected bytes"):
            c.consume(self.root, a.base, record)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            c.consume(self.root, a.base, record)

    def test_receipt_failure_rolls_back_pointer(self):
        a, b = self.pair()
        with c.connect(self.root) as db, db:
            db.execute("""CREATE TRIGGER fail_receipt BEFORE UPDATE ON attempts
                          BEGIN SELECT RAISE(ABORT,'receipt failed'); END""")
        with self.assertRaisesRegex(c.sqlite3.IntegrityError, "receipt failed"):
            c.publish(self.root, a)
        with c.connect(self.root) as db, db:
            self.assertEqual(db.execute("SELECT * FROM cache").fetchone(), c.fields(a.base))
            self.assertIsNone(c.receipt(db, a))
            db.execute("DROP TRIGGER fail_receipt")
        self.assertEqual(c.publish(self.root, b), "won")

    def test_valid_next_revision_is_wrong_for_this_job(self):
        a, b = self.pair()
        with c.connect(self.root) as db, db:
            db.execute("UPDATE cache SET revision='rev8', generation=8, image=?", (b.candidate,))
        self.assertEqual(c.publish(self.root, a), "lost")
        _, current = c.reconcile(self.root, a)
        with self.assertRaisesRegex(ValueError, "different build"):
            c.consume(self.root, a.base, current)

    def test_unchanged_record_is_not_a_replacement(self):
        a, _ = self.pair()
        with self.assertRaisesRegex(ValueError, "no replacement"):
            c.consume(self.root, a.base, a.base)

    def test_compute_per_accepted_replacement(self):
        self.assertEqual(c.compute(1, 1), Decimal("0.00215"))
        self.assertEqual(c.compute(1, 2), Decimal("0.00230"))
        self.assertEqual(c.compute(2, 2), Decimal("0.00430"))


if __name__ == "__main__":
    unittest.main()
