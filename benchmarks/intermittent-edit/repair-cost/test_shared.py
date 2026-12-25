import unittest
from pathlib import Path

from audit import Invalid, load
from shared import report

ROOT = Path(__file__).resolve().parent


class SharedWindow(unittest.TestCase):
    def setUp(self):
        self.batch = load(ROOT / "shared-batch.json")
        self.prior = load(ROOT / "shared-prior.json")
        self.current = load(ROOT / "shared-current.json")
        self.data = self.current["data"]

    def check(self):
        return report(self.batch, self.current, self.prior)

    def test_peer_with_same_app_and_tag_and_failure_without_metadata(self):
        self.data["sandboxes"].reverse()
        self.assertEqual(self.check(), (
            "USD tracked 0.0060 | other IDs 0.0040 | unallocated 0.0005 | org 0.0105\n"
            "2/2 accepted | tracked USD 0.003000000 per pass\n"
            "Change in tracked USD +0.0005 | replace prior report"
        ))

    def test_unchanged_snapshot(self):
        self.assertIn("Change in tracked USD +0.0000",
                      report(self.batch, self.current, self.current))

    def test_provisional_snapshot(self):
        self.data["status"] = "provisional"
        with self.assertRaisesRegex(Invalid, "settled"):
            self.check()

    def test_moving_end(self):
        self.prior["data"]["period"]["end"] = "2026-12-10T11:01:00Z"
        with self.assertRaisesRegex(Invalid, "original window"):
            self.check()

    def test_equivalent_offsets(self):
        self.data["period"]["end"] = "2026-12-10T06:00:00-05:00"
        self.assertIn("2/2 accepted", self.check())

    def test_app_filter(self):
        self.data["unallocated"] = None
        with self.assertRaisesRegex(Invalid, "unfiltered"):
            self.check()

    def test_wait_for_missing_row(self):
        self.data["sandboxes"][2]["sandbox_id"] = "sb-other"
        with self.assertRaisesRegex(Invalid, "missing metered ID"):
            self.check()

    def test_conflicting_app(self):
        self.data["sandboxes"][2]["app_id"] = "different-app"
        with self.assertRaisesRegex(Invalid, "app ID conflicts"):
            self.check()

    def test_worker_charged_twice(self):
        self.batch["workers"].append("sb-pass")
        with self.assertRaisesRegex(Invalid, "ID used twice"):
            self.check()

    def test_duplicate_row(self):
        self.data["sandboxes"].append(self.data["sandboxes"][0])
        with self.assertRaisesRegex(Invalid, "duplicate export ID"):
            self.check()

    def test_reject_unknown_or_duplicate_acceptance(self):
        for verdict in (None, True):
            self.batch["attempts"][0]["accepted"] = verdict
            with self.assertRaises(Invalid):
                self.check()

    def test_no_accepted_tasks(self):
        for attempt in self.batch["attempts"]:
            attempt["accepted"] = False
        with self.assertRaisesRegex(Invalid, "no accepted tasks"):
            self.check()

    def test_unreconciled(self):
        self.data["total_cost_usd"] = 0
        with self.assertRaisesRegex(Invalid, "total mismatch"):
            self.check()
