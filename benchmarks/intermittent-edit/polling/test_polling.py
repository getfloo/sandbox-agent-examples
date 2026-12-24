import unittest
from fractions import Fraction as F
from unittest.mock import patch

import polling as p


class PollingTest(unittest.TestCase):
    def test_last_use_only(self):
        row = p.estimate([])
        self.assertEqual((row.ram_s, row.disk_s, row.compute), (600, 3000, F("0.00125")))

    def test_quarter_hour(self):
        row = p.estimate([900, 1800, 2700])
        self.assertEqual((row.ram_s, row.disk_s, row.compute), (2400, 1200, F("0.005009375")))

    def test_overlapping_windows(self):
        with p.listener() as port, patch.object(p, "probe", wraps=p.probe) as calls:
            row = p.replay(port, 300, 600, F("0.25"))
            self.assertEqual(calls.call_count, 11)
        self.assertEqual((row.ram_s, row.disk_s, row.compute), (3600, 0, F("0.007534375")))

    def test_boundaries_against_independent_per_second_count(self):
        events = [50, 200, 800, 1490, 3599]
        for window in (600, 900, 4000):
            expected = sum(any(t <= s < t + window for t in [0] + events) for s in range(3600))
            row = p.estimate(events, window)
            self.assertEqual(row.ram_s, expected)
            self.assertEqual(row.disk_s + row.ram_s, 3600)

    def test_longer_keep_warm(self):
        self.assertEqual(p.estimate([900, 1800, 2700], 1200).disk_s, 0)

    def test_cpu_is_an_input(self):
        row = p.estimate([300], per_probe=F("2.5"))
        self.assertEqual(row.compute - p.estimate([300], per_probe=0).compute, F("0.00003125"))

    def test_invalid_inputs(self):
        for events in ([-1], [0], [3600], [60, 60], [300, 200]):
            with self.assertRaises(ValueError):
                p.estimate(events)
        with self.assertRaises(ValueError):
            p.estimate([], 599)
        with self.assertRaises(ValueError):
            p.estimate([300], per_probe=-1)

    def test_stale_listener_fails_even_on_200(self):
        with p.listener(b"review-7") as port, self.assertRaisesRegex(RuntimeError, "review-8"):
            p.replay(port, 900, 600, F("0.25"))
