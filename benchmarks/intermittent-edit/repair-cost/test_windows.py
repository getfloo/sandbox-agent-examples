from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
import unittest

from audit import Invalid, load
from windows import combine, cycles

ROOT = Path(__file__).parent / "hourly"


class Windows(unittest.TestCase):
    def setUp(self):
        self.batch, self.whole, self.a, self.b, self.c = [
            load(ROOT / (s + ".json")) for s in ("manifest", "whole", "early", "late", "corrected")
        ]

    def check(self):
        return combine(self.batch, self.whole, [self.b, self.a], self.c)

    def test_late_correction_once(self):
        self.assertEqual(self.check(), combine(self.batch, self.whole, [self.a, self.c]))
        self.assertIn("1/1 accepted | tracked USD 0.001612500 per pass", self.check())

    def test_stale_export(self):
        with self.assertRaisesRegex(Invalid, "cost mismatch"):
            combine(self.batch, self.whole, [self.a, self.b])

    def test_matching_total_wrong_ids(self):
        rows = self.a["data"]["sandboxes"]
        rows[0]["total_cost_usd"] += D(".0001")
        rows[1]["total_cost_usd"] -= D(".0001")
        with self.assertRaisesRegex(Invalid, "cost mismatch"):
            self.check()

    def test_overlap_and_gap(self):
        for edge in ("10:59:59", "11:00:01"):
            self.a["data"]["period"]["end"] = "2026-12-10T" + edge + "Z"
            with self.assertRaisesRegex(Invalid, "gap or overlap"):
                self.check()

    def test_duplicate_bounds_in_another_zone(self):
        shifted = deepcopy(self.a)
        shifted["data"]["period"]["end"] = "2026-12-10T06:00:00-05:00"
        with self.assertRaisesRegex(Invalid, "duplicate interval"):
            combine(self.batch, self.whole, [self.a, shifted, self.c])

    def test_partial_replacement(self):
        self.c["data"]["period"]["start"] = "2026-12-10T11:01:00Z"
        with self.assertRaisesRegex(Invalid, "matching bounds"):
            self.check()

    def test_duplicate_id_within_one_period(self):
        rows = self.a["data"]["sandboxes"]
        rows.append(rows[0])
        with self.assertRaisesRegex(Invalid, "duplicate ID"):
            self.check()

    def test_worker_only_present_in_one_period(self):
        moved = self.a["data"]["sandboxes"].pop(0)["total_cost_usd"]
        self.a["data"]["total_cost_usd"] -= moved
        self.c["data"]["sandboxes"][0]["total_cost_usd"] += moved
        self.c["data"]["total_cost_usd"] += moved
        self.assertIn("1/1 accepted", self.check())

    def test_unallocated_cannot_be_moved_to_worker(self):
        self.a["data"]["unallocated"]["total_cost_usd"] += D(".0001")
        self.a["data"]["sandboxes"][0]["total_cost_usd"] -= D(".0001")
        with self.assertRaisesRegex(Invalid, "cost mismatch"):
            self.check()

    def test_unsettled_or_filtered_part(self):
        for key, value in (("status", "provisional"), ("unallocated", None)):
            with self.subTest(key=key):
                part = deepcopy(self.a)
                part["data"][key] = value
                with self.assertRaises(Invalid):
                    combine(self.batch, self.whole, [part, self.c])

    def test_bad_archive(self):
        with self.assertRaisesRegex(Invalid, "unexpected archive"):
            cycles(b"{}")
