import unittest
from decimal import Decimal as D
from audit import Invalid
from jobs import costs, sample


class Allocation(unittest.TestCase):
    def setUp(self):
        self.args = sample()
        _, export, self.owners = self.args
        self.data = export["data"]
        self.failed = next(r for r in self.data["sandboxes"] if r["sandbox_id"] == "sb-failed")

    def test_charge_failure_and_retry(self):
        jobs, worker, other, unallocated = costs(*self.args)
        self.assertEqual(sum(jobs["A", "shipping"].values()), D("0.0035"))
        self.assertEqual(jobs["A", "shipping"]["blob_storage"], D("0.0001"))
        self.assertEqual(sum(jobs["B", "discount"].values()), D("0.0015"))
        self.assertEqual((worker, other, unallocated), (D(".001"), D(".004"), D(".0005")))

    def test_missing_line(self):
        self.failed["lines"].pop(0)
        with self.assertRaises(Invalid):
            costs(*self.args)

    def test_unknown_meter(self):
        self.failed["lines"][0]["rate_key"] = "unknown"
        with self.assertRaises(Invalid):
            costs(*self.args)

    def test_missing_owner(self):
        del self.owners["shipping"]
        with self.assertRaises(Invalid):
            costs(*self.args)

    def test_provisional(self):
        self.data["status"] = "provisional"
        with self.assertRaises(Invalid):
            costs(*self.args)
