from decimal import Decimal as D
import unittest

from nightly import hour, nightly


class DutyCycle(unittest.TestCase):
    def test_thirty_full_runs(self):
        self.assertEqual(nightly()["total"], D("0.13125"))
        self.assertEqual(nightly()["per_success"], D("0.004375"))

    def test_failure_and_warm_are_period_totals(self):
        lines = nightly(failed_seconds=300, warm_seconds=31 * 5)
        self.assertEqual(lines["failed"], D("0.004375"))
        self.assertEqual(lines["warm"], 155 * D("0.01875") / 3600)
        self.assertEqual(lines["per_success"], lines["total"] / 30)

    def test_retention_is_separate_from_compute(self):
        lines = nightly(standby_seconds=3600, paused_seconds=730 * 3600,
                        workspace_mib_hours=730 * 1024)
        self.assertEqual(lines["standby"], D("0.0075"))
        self.assertEqual(lines["paused"], D("0.0167"))
        self.assertEqual(lines["files"], D("0.0334"))
        self.assertEqual(lines["successful"], nightly()["total"])

    def test_one_hour_alternatives_include_memory(self):
        self.assertEqual(hour(), {"full": (120, D("0.12")), "floor": (45, D("0.06375")),
                                  "split": (35, D("0.03875"))})

    def test_invalid_totals(self):
        for inputs in (dict(nights=0), dict(seconds=0), dict(warm_seconds=-1),
                       dict(paused_seconds=True), dict(failed_seconds=0.5)):
            with self.assertRaises(ValueError):
                nightly(**inputs)
