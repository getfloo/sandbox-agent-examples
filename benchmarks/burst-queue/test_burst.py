import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import burst as b


class Burst(unittest.TestCase):
    def test_cold_and_cached_start_same_work(self):
        for profile, p50, p95, last in [("cold", 9517, 17472, 17558),
                                        ("cached", 7517, 13972, 14058)]:
            rows = b.simulate(profile)
            summary = b.summarize(rows)
            self.assertEqual(summary["snapshot"], b.SNAPSHOT)
            self.assertEqual(summary["arrival_to_correct_ms"],
                             dict(n=100, p50=p50, p95=p95, maximum=last))
            self.assertEqual(summary["last_correct_ms"], last)
            self.assertEqual(summary["last_release_ms"], last + 1000)
            self.assertEqual(summary["outcomes"],
                             dict(capacity=1, timeout=1, failed=1, wrong=1, correct=100))
            self.assertEqual(summary["queue_ms"]["n"], 104)
            self.assertEqual(summary["admission_to_correct_ms"]["p95"], 1694 if profile == "cold" else 1194)

    def test_bad_payload_cannot_pass(self):
        for bad in [b.EXPECTED[0], b.EXPECTED[7][:-1], [True, 0, 0, ""], None]:
            rows = b.simulate()
            rows[7]["output"] = bad
            with self.assertRaises(ValueError):
                b.summarize(rows)

    def test_missing_duplicate_or_mixed_input(self):
        rows = b.simulate()
        for bad in [rows[1:], rows + rows[-1:], rows[:-1] + b.simulate("cached")[-1:]]:
            with self.assertRaises(ValueError):
                b.summarize(bad)
        rows[20]["snapshot"] = "new"
        with self.assertRaises(ValueError):
            b.summarize(rows)

    def test_incomplete_is_not_a_finish(self):
        stats = b.summarize(b.simulate(retry=False))
        self.assertEqual(stats["missing"], [0, 1, 2, 3])
        self.assertIsNone(stats["last_correct_ms"])
        self.assertEqual(stats["arrival_to_correct_ms"]["n"], 96)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.json"
            run = subprocess.run([sys.executable, b.__file__, "--no-retry", "--save", path],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 1)
            self.assertEqual(json.loads(path.read_text())["summary"], stats)

    def test_timing_order_and_retry_bound(self):
        for key, value in [("queued", 0), ("admit", -1), ("attempt", 3), ("release", 1),
                           ("busy", -5), ("tail", 20)]:
            rows = b.simulate()
            rows[-1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                b.summarize(rows)

    def test_denied_attempt_costs_no_vm_time_in_model(self):
        result = b.summarize(b.simulate())
        costs = result["model"]
        self.assertEqual(costs["warm_ms"], 103000)
        self.assertEqual(costs["busy_ms"], 171755)
        self.assertAlmostEqual(costs["floo_credits"], 0.00304121875)
        self.assertAlmostEqual(costs["e2b_usd"], 0.00446476875)
        self.assertAlmostEqual(costs["modal_usd"], 0.006331728975)
        self.assertAlmostEqual(costs["floo_per_correct"], costs["floo_credits"]/100)

    def test_reserved_slots_delay_completion(self):
        full = b.summarize(b.simulate(slots=64))
        shared = b.summarize(b.simulate(slots=48))
        self.assertEqual(full["last_correct_ms"], 6201)
        self.assertEqual(shared["last_correct_ms"], 6954)
        self.assertEqual(full["model"], shared["model"])
        with self.assertRaises(ValueError):
            b.simulate(slots=0)

    def test_real_worker_requires_fresh_directory(self):
        with TemporaryDirectory() as tmp:
            cmd = [sys.executable, "-I", b.TASK, "0"]
            first = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, check=True)
            self.assertTrue(b.correct(0, json.loads(first.stdout)))
            again = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True)
            self.assertNotEqual(again.returncode, 0)
            self.assertIn("FileExistsError", again.stderr)


if __name__ == "__main__":
    unittest.main()
