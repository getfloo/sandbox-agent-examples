import unittest
from unittest.mock import patch

from resident import D, price, replay, verify


class Resident(unittest.TestCase):
    def test_same_final_source_different_coverage(self):
        sparse = replay(6)
        full = replay(1)
        self.assertEqual(sparse, [full[5], full[11]])
        self.assertEqual(price(full, 1)["total"], D("0.024025"))
        self.assertEqual(price(full, 1)["e2b"], D("0.1656"))

    def test_lost_receipt_changes_choice(self):
        rows = replay(6, True)
        self.assertEqual([r[:2] for r in rows], [(6, 1), (12, 1), (12, 2)])
        self.assertIsNone(rows[1][3])
        self.assertEqual(rows[1][2], rows[2][2])
        two = price(replay(6), 6)
        three = price(rows, 6)
        self.assertEqual(two["lite"], D("0.00765"))
        self.assertLess(two["total"], two["keep_alive"])
        self.assertEqual(three["total"], D("0.01174375"))
        self.assertGreater(three["total"], three["keep_alive"])

    def test_worker_activity_can_reverse_the_result(self):
        rows = replay(6)
        low = price(rows, 6, worker_seconds=69)
        high = price(rows, 6, worker_seconds=70)
        self.assertLess(low["total"], low["keep_alive"])
        self.assertGreater(high["total"], high["keep_alive"])

    def test_no_unverified_pass_or_duplicate(self):
        rows = replay(6, True)
        for bad in (rows[:-1], rows[1:], rows + rows[-1:],
                    rows[:-1] + [(12, 2, rows[0][2], rows[-1][3])],
                    rows[:-1] + [(12, 2, rows[2][2], "5006 3 passed")]):
            with self.assertRaises(ValueError):
                price(bad, 6)

    def test_changed_file_stops_retry(self):
        def change(root, check, source, data, revision):
            result = verify(root, check, source, data, revision)
            source.write_text("changed")
            return result
        with patch("resident.verify", side_effect=change) as run:
            with self.assertRaisesRegex(ValueError, "changed before test"):
                replay(12, True)
            self.assertEqual(run.call_count, 1)

    def test_idle_and_input_limits(self):
        rows = replay(12)
        self.assertEqual(price(rows, 12, 0, 0)["total"], D("0.00875"))
        for worker, warm in ((-1, 5), (3601, 5), (12, -1), (12, 31)):
            with self.assertRaises(ValueError):
                price(rows, 12, worker, warm)
        with self.assertRaises(ValueError):
            replay(5)
