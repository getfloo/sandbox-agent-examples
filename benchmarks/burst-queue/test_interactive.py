from dataclasses import replace
from hashlib import sha256
import unittest

from historical import summarize
from interactive import ARRIVALS, BATCH, USER, ROSTER, dispatch, payload, verify
from pace import Bucket


class Interactive(unittest.TestCase):
    def setUp(self):
        self.outputs = [sha256(payload(j)).hexdigest() for j in BATCH + USER]
        self.rows = dispatch(4, 4, self.outputs, 1600)

    def test_wait_and_tradeoff(self):
        for i, arrival in enumerate(ARRIVALS):
            for slots, tokens, waits, last in [(0, 0, [150, 2100], 8400),
                                              (4, 0, [150, 0], 8600),
                                              (4, 4, [0, 0], 8800)]:
                rows = dispatch(slots, tokens, self.outputs, arrival)
                report = verify(rows, ROSTER, arrival)
                self.assertEqual(report["interactive"]["queue_ms"]["maximum"], waits[i])
                self.assertEqual(report["interactive"]["correct_ms"]["n"], 4)
                self.assertEqual(report["batch"]["last_correct_ms"], last)
                self.assertEqual(len(rows), 104)
                for row in rows:
                    held = [r for r in rows if r.dispatch <= row.dispatch < r.released]
                    self.assertLessEqual(len(held), 56)
                    self.assertLessEqual(sum(r.job in BATCH for r in held), 56 - slots)

    def test_create_budget(self):
        bucket = Bucket(rate=20, capacity=20)
        self.assertTrue(all(bucket.take(0, reserve=4) for _ in range(16)))
        self.assertFalse(bucket.take(0, reserve=4))
        self.assertTrue(all(bucket.take(0) for _ in range(4)))
        self.assertFalse(bucket.take(49))
        self.assertTrue(bucket.take(50))

    def test_old_success_cannot_fill_a_hole(self):
        current = dict(ROSTER)
        current[7] = (2, "retry-7")
        stale = next(r for r in self.rows if r.job == 7)
        rows = [r for r in self.rows if r.job != 99]
        rows.append(replace(stale, attempt=2, workspace="retry-7", digest="bad"))
        batch = verify(rows, current, 1600)["batch"]
        self.assertEqual(batch["missing"], [7, 99])
        self.assertIsNone(batch["last_correct_ms"])
        rows[-1] = replace(rows[-1], digest=stale.digest)
        self.assertEqual(verify(rows, current, 1600)["batch"]["missing"], [99])

    def test_interactive_checksum(self):
        self.outputs[101] = self.outputs[102]
        report = verify(dispatch(4, 4, self.outputs, 1600), ROSTER, 1600)
        self.assertEqual(report["interactive"]["missing"], [101])
        self.assertIsNone(report["interactive"]["last_correct_ms"])
        self.assertEqual(report["batch"]["correct_ms"]["n"], 100)

    def test_reuse_duplicate_and_bad_clock(self):
        with self.assertRaises(ValueError):
            verify(self.rows, {**ROSTER, 1: ROSTER[0]}, 1600)
        with self.assertRaises(ValueError):
            verify(self.rows + self.rows[:1], ROSTER, 1600)
        with self.assertRaises(ValueError):
            verify([replace(self.rows[0], created=9999)], ROSTER, 1600)

    def test_historical_parser_requires_all_100(self):
        lines = ['[floo] Task %s/100: success {"ttiMs":%s}' % (i, i) for i in range(1, 101)]
        self.assertEqual(summarize(lines)["median"], 50.5)
        self.assertEqual(summarize(lines)["p95"], 95)
        for bad in (lines[1:], lines + lines[:1], lines[:-1] + ["[floo] Task 100/100: FAILED"]):
            with self.assertRaises(ValueError):
                summarize(bad)
