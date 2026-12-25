import unittest
from decimal import Decimal as D

from audit import Invalid
from resize import TRACES, check_trace, per_pass, worker


def check(rows):
    return check_trace(rows, D("0.020"), D("0.010"))


class Resize(unittest.TestCase):
    def test_equal_meters_different_times(self):
        self.assertEqual(check(TRACES["A"]), 90)
        self.assertEqual(check(TRACES["B"]), 54)

    def test_one_denominator_fails_both(self):
        for gib in [D("0.5"), D("2")]:
            self.assertNotIn(D("0.020") * 3600 / gib, (54, 90))

    def test_treating_target_as_immediate_change_breaks_totals(self):
        with self.assertRaisesRegex(Invalid, "memory mismatch"):
            check([(0, 18, 512), (18, 24, 2048), (24, 36, 512)] + TRACES["A"][2:])

    def test_no_interpolation(self):
        for start in [35, 37]:
            with self.assertRaisesRegex(Invalid, "incomplete or overlapping"):
                check(TRACES["A"][:2] + [(start, 186, 0), TRACES["A"][-1]])
        with self.assertRaisesRegex(Invalid, "incomplete window"):
            check(TRACES["A"][:-1])

    def test_wrong_id_usage(self):
        with self.assertRaisesRegex(Invalid, "memory mismatch"):
            check_trace(TRACES["B"], D("0.020") + D(120) / 3600, D("0.010"))
        with self.assertRaisesRegex(Invalid, "CPU outside model"):
            check_trace(TRACES["B"], D("0.020"), D(0))

    def test_worker_standby_keeps_memory(self):
        self.assertEqual(worker(0), D("0.0005"))
        self.assertEqual(worker(96), D("0.0008"))
        self.assertEqual(worker(240), D("0.00125"))

    def test_failed_attempt_and_two_worker_windows(self):
        a = ("1", "task", False, D("0.00075"))
        b = ("2", "task", True, D("0.00075"))
        self.assertEqual(per_pass([b], worker()), D("0.00155"))
        self.assertEqual(per_pass([a, b], 2 * worker()), D("0.00310"))

    def test_unknown_or_duplicate_results(self):
        a = ("a", "task", True, D(0))
        for rows in [[a, a], [a, ("b", "task", True, D(0))],
                     [("a", "task", None, D(0))], [("a", "task", False, D(0))]]:
            with self.assertRaises(Invalid):
                per_pass(rows, worker())
