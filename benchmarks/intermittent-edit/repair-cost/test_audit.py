import tempfile
import unittest
from pathlib import Path

import audit


class TestAudit(unittest.TestCase):
    def setUp(self):
        self.export = audit.load(audit.ROOT / "example-export.json")
        self.data = self.export["data"]
        self.batch = audit.load(audit.ROOT / "example-batch.json")

    def run_batch(self):
        return audit.reconcile(self.export, self.batch)

    def test_historical_windows(self):
        source = (audit.ROOT / "opencode-click-costs.json").read_bytes()
        rows = audit.history(source)
        self.assertEqual(len(rows), 4)
        self.assertIn("0.002732420 | 2 | 0.005767985417", rows[0])
        self.assertIn("0.002732420 | 0.5 | 0.002059994792", rows[1])
        self.assertIn("0.001033720 | 0.5 | 0.001935135417", rows[3])
        with self.assertRaises(audit.Invalid):
            audit.history(source.replace(b"395519", b"395520"))

    def test_worker_failure_retry_and_storage(self):
        result = self.run_batch()
        self.assertIn("Attempts 4 | 2/3 unique tasks passed", result)
        self.assertIn("0.004000000 per pass", result)
        self.assertNotIn("sb-", result)

    def test_two_verified_attempts_one_job(self):
        self.batch["attempts"][0]["accepted"] = True
        self.assertIn("0.004000000 per pass", self.run_batch())

    def test_no_pass(self):
        for row in self.batch["attempts"]:
            row["accepted"] = False
        with self.assertRaisesRegex(audit.Invalid, "undefined"):
            self.run_batch()

    def test_no_provisional_or_filtered_exports(self):
        for k, value in [("status", "provisional"), ("unallocated", None), ("currency", "EUR")]:
            with self.subTest(k=k):
                old = self.data[k]
                self.data[k] = value
                with self.assertRaises(audit.Invalid):
                    self.run_batch()
                self.data[k] = old

    def test_unknown_attempt_or_worker(self):
        self.batch["workers"] = []
        with self.assertRaises(audit.Invalid):
            self.run_batch()
        self.batch["workers"] = ["sb-worker", "sb-extra"]
        with self.assertRaises(audit.Invalid):
            self.run_batch()

    def test_duplicate_id(self):
        self.batch["workers"].append("sb-first")
        with self.assertRaises(audit.Invalid):
            self.run_batch()
        self.data["sandboxes"].append(self.data["sandboxes"][0])
        with self.assertRaisesRegex(audit.Invalid, "duplicate export"):
            self.run_batch()

    def test_wrong_window(self):
        self.batch["end"] = "2026-12-11T11:00:00Z"
        with self.assertRaises(audit.Invalid):
            self.run_batch()
        self.batch["start"] = self.data["period"]["start"] = "2026-11-30T10:00:00Z"
        self.data["period"]["end"] = self.batch["end"]
        with self.assertRaisesRegex(audit.Invalid, "invalid window"):
            self.run_batch()

    def test_shared_window(self):
        self.batch["exclusive_window"] = False
        with self.assertRaises(audit.Invalid):
            self.run_batch()

    def test_ledger_mismatch(self):
        self.data["total_cost_usd"] = audit.D("0.0075")
        with self.assertRaisesRegex(audit.Invalid, "total mismatch"):
            self.run_batch()

    def test_bad_types(self):
        self.batch["attempts"][0]["accepted"] = "false"
        with self.assertRaises(audit.Invalid):
            self.run_batch()
        for bad in [True, audit.D("-1"), audit.D("NaN"), "1"]:
            with self.assertRaises(audit.Invalid):
                audit.amount({"total_cost_usd": bad})

    def test_ambiguous_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "window.json"
            f.write_text('{"status":"provisional","status":"settled"}')
            with self.assertRaises(audit.Invalid):
                audit.load(f)


if __name__ == "__main__":
    unittest.main()
