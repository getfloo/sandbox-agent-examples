from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import grader_ledger as ledger
from grader_ledger import JOBS, Attempt, grader


class CostTests(unittest.TestCase):
    def setUp(self):
        self.export = ledger.example_export()
        self.data = self.export["data"]
        self.attempts = (Attempt("sb-a1", JOBS[0], "crash"), Attempt("sb-a2", JOBS[0], "pass"),
                         Attempt("sb-b1", JOBS[1], "pass"), Attempt("sb-b2", JOBS[2], "failed"))

    def test_local_crash_and_recovery(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(ledger.scenario(root), self.attempts)
            self.assertEqual(len(list((root / "archive").glob("*.json"))), 10)
            self.assertFalse(list((root / "cache").iterdir()))

    def test_only_the_exited_child_loses_its_pin(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            grader.setup(root)
            grader.start(root)
            reader = ledger.Reader(root)
            with reader.child as child:
                self.assertEqual(child.stdout.readline().strip(), "pinned")
                with grader.write(root) as db:
                    db.execute("INSERT INTO readers VALUES('other-reader')")
                self.assertFalse(reader.recover())
                child.stdin.close()
                self.assertEqual(child.wait(timeout=10), 23)
            self.assertTrue(reader.recover())
            with grader.write(root) as db:
                self.assertEqual(db.execute("SELECT * FROM readers").fetchall(), [("other-reader",)])

    def test_customer_scope_and_shared_cost(self):
        report, files = ledger.reconcile(self.export, self.attempts)
        self.assertEqual(report[JOBS[0]]["attempts"], 2)
        self.assertEqual(report[JOBS[0]]["direct"], D("0.00181250"))
        self.assertEqual(report[JOBS[0]]["worker"], D("0.000825"))
        self.assertTrue(report[JOBS[1]]["passed"])
        self.assertFalse(report[JOBS[2]]["passed"])
        self.assertEqual(files, D("0.00104375"))
        self.assertEqual(sum(x["direct"]+x["worker"] for x in report.values()) + files,
                         D("0.00631875"))

    def test_revised_export_replaces_prior_snapshot(self):
        old, _ = ledger.reconcile(self.export, self.attempts)
        self.data["sandboxes"][0]["total_cost_usd"] = "0.00190625"
        self.data["total_cost_usd"] = "0.00731875"
        new, _ = ledger.reconcile(self.export, self.attempts)
        self.assertEqual(new[JOBS[0]]["direct"] - old[JOBS[0]]["direct"], D("0.001"))
        self.assertEqual(new[JOBS[1]], old[JOBS[1]])

    def test_reject_incomplete_or_wrong_window(self):
        for key, value in [("status", "provisional"), ("unallocated", None),
                           ("currency", "EUR"), ("total_cost_usd", "0"),
                           ("period", {"start": "wrong", "end": ledger.PERIOD[1]})]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                ledger.reconcile({"success": True, "data": {**self.data, key: value}}, self.attempts)

    def test_missing_duplicate_and_unknown_rows(self):
        for attempts in (self.attempts[:-1], self.attempts + self.attempts[:1]):
            with self.assertRaises(ValueError):
                ledger.reconcile(self.export, attempts)
        self.data["sandboxes"].append(self.data["sandboxes"][0])
        with self.assertRaisesRegex(ValueError, "duplicate export"):
            ledger.reconcile(self.export, self.attempts)

    def test_duplicate_pass(self):
        with self.assertRaisesRegex(ValueError, "duplicate accepted"):
            ledger.reconcile(self.export, (Attempt("sb-a1", JOBS[0], "pass"), *self.attempts[1:]))

    def test_rates_and_units(self):
        m = ledger.model()
        self.assertEqual(4*m["test"], D("0.003625"))
        self.assertEqual(m["e2b"], D("0.00429"))
        self.assertEqual(m["modal"], D("0.00608388"))
        self.assertEqual(m["attached_wait"], D("0.001875"))


if __name__ == "__main__":
    unittest.main()
