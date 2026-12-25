import unittest
from decimal import Decimal as D

from audit import Invalid
from dispatch import RECORDS, deleted, reconcile


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.batch, self.export = deleted()

    def check(self, records=RECORDS):
        return reconcile(self.batch, self.export, records)

    def test_order_and_deleted_metadata(self):
        self.export["data"]["sandboxes"].reverse()
        costs, worker, other, residual = self.check(reversed(RECORDS))
        self.assertEqual(set(costs), {("A", "42", "shipping"), ("B", "42", "discount")})
        self.assertEqual(sum(costs["A", "42", "shipping"].values()), D(".0035"))
        self.assertEqual(sum(costs["B", "42", "discount"].values()), D(".0015"))
        self.assertEqual((worker, other, residual), (D(".001"), D(".004"), D(".0005")))
        self.assertEqual(self.check(), (costs, worker, other, residual))

    def test_same_customer_reuses_number(self):
        costs, *_ = self.check(RECORDS[:2] + (("sb-pass", "discount", "A", "42"),))
        self.assertEqual(set(costs), {("A", "42", "discount"), ("A", "42", "shipping")})

    def test_retry_changed_owner(self):
        with self.assertRaisesRegex(Invalid, "owner"):
            self.check(RECORDS[:1] + (("sb-retry", "shipping", "B", "42"),) + RECORDS[2:])

    def test_duplicate_binding(self):
        with self.assertRaisesRegex(Invalid, "duplicate"):
            self.check(RECORDS + RECORDS[:1])

    def test_missing_failed_attempt(self):
        with self.assertRaisesRegex(Invalid, "missing"):
            self.check(RECORDS[1:])

    def test_wrong_internal_job(self):
        self.batch["attempts"][0]["task"] = "discount"
        with self.assertRaisesRegex(Invalid, "mismatched"):
            self.check()

    def test_extra_binding(self):
        with self.assertRaisesRegex(Invalid, "unmatched"):
            self.check(RECORDS + (("sb-missing", "refund", "B", "42"),))
