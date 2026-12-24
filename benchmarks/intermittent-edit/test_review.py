import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

import review as r


class TestReview(unittest.TestCase):
    def setUp(self):
        self.bill = dict(cohort="fixture", unit="synthetic", settled=True,
                         usage=dict.fromkeys(r.COSTS, 1))
        self.row = dict(cohort="fixture", cleanup=True, elapsed_s=301, smoke=False,
                        first_line_s=dict.fromkeys(r.STEPS, 0.2), read_s=[.1, .2],
                        write_s=[.1, .3], patch_sha256=r.digest(r.PATCH),
                        output_sha256=r.digest("\n".join(r.LINES) + "\n"))
        self.rows = [dict(self.row, id=i) for i in range(1, 1001)]

    def test_cost_and_samples(self):
        self.rows[0] = dict(id=1, cohort="fixture", cleanup=True, failure="timeout")
        result = r.summarize(self.rows, self.bill)
        self.assertEqual(result["passed"], 999)
        self.assertEqual(result["usage_per_pass"], 9 / 999)
        self.assertEqual(result["seconds"]["initial"]["n"], 999)
        self.assertEqual(result["seconds"]["read"]["n"], 1998)
        self.assertEqual(r.stats(range(1, 1001))["p95"], 950)

    def test_no_pass(self):
        result = r.summarize((dict(x, failure="timeout") for x in self.rows), self.bill)
        self.assertIsNone(result["usage_per_pass"])
        self.assertEqual(result["seconds"]["immediate"], {"n": 0})

    def test_incomplete_or_mixed(self):
        for change in (dict(id=2), dict(cohort="other"), dict(patch_sha256="bad"),
                       dict(output_sha256="bad"), dict(smoke=True), dict(elapsed_s=299),
                       dict(read_s=[0, float("nan")]), dict(cleanup=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                r.summarize([dict(self.rows[0], **change)] + self.rows[1:], self.bill)
        with self.assertRaises(ValueError):
            r.summarize(self.rows[:-1], self.bill)

    def test_bad_costs(self):
        for change in (dict(settled=False), dict(usage={}),
                       dict(usage=dict(self.bill["usage"], prep=-1))):
            with self.assertRaises(ValueError):
                r.summarize(self.rows, dict(self.bill, **change))

    def test_lost_file(self):
        with TemporaryDirectory() as folder:
            ws = r.Local(Path(folder))
            with patch.object(ws, "read", return_value=""), patch.object(ws, "close") as close:
                with self.assertRaisesRegex(ValueError, "lost source"):
                    r.run_session(lambda: ws, smoke=True)
                close.assert_called_once()

    def test_schedule(self):
        now = 0
        events = []

        def advance(dt):
            nonlocal now
            now += dt

        class Fake(r.Local):
            def command(self, duration):
                events.append(now)
                advance(duration)
                k = len(events) - 1
                return int(k != 3), r.LINES[k], now - duration

            def read(self, name):
                if name == "shipping.py":
                    edits.append(now)
                return super().read(name)

        edits = []
        with TemporaryDirectory() as folder, patch.object(r.time, "sleep", advance), \
                patch.object(r.time, "monotonic", lambda: now):
            result = r.run_session(lambda: Fake(Path(folder)))
        self.assertEqual(events, [0, 5, 135, 285])
        self.assertEqual(edits, [75, 210, 300])
        self.assertEqual(result["elapsed_s"], 300)
