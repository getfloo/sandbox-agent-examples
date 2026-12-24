from decimal import Decimal as D
import unittest

from status_reads import read_status, replay, savings


class Status(unittest.TestCase):
    def test_reordered_valid_zero_and_missing(self):
        replay()

    def test_budget_exhaustion_keeps_unprocessed_separate(self):
        calls = []

        def fetch(ids):
            calls.append(ids)
            return 7, [], [3]

        self.assertEqual(read_status([1, 3], 7, fetch), ({}, [1], [3]))
        self.assertEqual(calls, [[1, 3], [3]])

    def test_new_generation_requires_new_plan(self):
        results = iter([(1, [(1, 0)], [2]), (2, [(2, 1)], [])])
        with self.assertRaisesRegex(ValueError, "generation"):
            read_status([1, 2], 1, lambda ids: next(results))

    def test_reject_inconsistent_reply(self):
        for rows, unresolved in [([(1, 1)], [1]), ([(2, 1)], []), ([], [1, 1]),
                                 ([(1, 1), (1, 1)], []), ([], [2]), ([(1, False)], [])]:
            with self.assertRaises(ValueError):
                read_status([1], 2, lambda ids: (2, rows, unresolved))

    def test_extra_write_threshold(self):
        self.assertEqual(savings(0), D("0.000066132"))
        self.assertEqual(savings(7), D("0.000007682"))
        self.assertEqual(savings(8), D("-0.000000668"))
        with self.assertRaises(ValueError):
            savings(-1)
