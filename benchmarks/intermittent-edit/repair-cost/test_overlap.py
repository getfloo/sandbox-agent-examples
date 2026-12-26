import unittest
from fractions import Fraction as F

from audit import Invalid
from dispatch import deleted
from overlap import SPANS, split


class Overlap(unittest.TestCase):
    def test_full_window(self):
        totals, shares, idle, other, pool = split(*deleted())
        a = ("A", "42", "shipping")
        b = ("B", "42", "discount")
        self.assertEqual(shares, {a: F(".0005"), b: F(".0004")})
        self.assertEqual(totals, {a: F(".0040"), b: F(".0019")})
        self.assertEqual((idle, other, pool), (F(".0001"), F(".004"), F(".0005")))
        self.assertEqual(sum(totals.values()) + idle + F(other) + F(pool), F(".0105"))

    def test_concurrent_attempts_share_one_vote(self):
        spans = (("sb-failed", 0, 6), *SPANS[1:])
        self.assertEqual(split(*deleted(), spans=spans), split(*deleted()))

    def test_missing_duplicate_or_bad_range(self):
        for spans in (SPANS[1:], SPANS + SPANS[:1], (("sb-failed", 0, 11), *SPANS[1:])):
            with self.subTest(spans=spans), self.assertRaises(Invalid):
                split(*deleted(), spans=spans)

    def test_unfiltered_settled_only(self):
        for change in ({"status": "provisional"}, {"unallocated": None}):
            batch, export = deleted()
            export["data"].update(change)
            with self.subTest(change=change), self.assertRaises(Invalid):
                split(batch, export)

    def test_pending_failure_receipt(self):
        batch, export = deleted()
        batch["attempts"][0]["accepted"] = None
        with self.assertRaises(Invalid):
            split(batch, export)

    def test_order_independent(self):
        self.assertEqual(split(*deleted(), spans=SPANS[::-1]), split(*deleted()))
