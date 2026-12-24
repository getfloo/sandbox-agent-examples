import json
import unittest

import fanout as f


class Fanout(unittest.TestCase):
    def test_retry_repeats_exact_group(self):
        for width in (1, 4):
            calls = []

            def record(group):
                calls.append(group)
                return json.dumps([[i, f.evaluate(i)] for i in group])

            result = f.run(width, True, record)
            self.assertEqual(result, "0ea2250c54383dffdab7af01f43b74be8eec38f11161647703b442f5c7cac7bb")
            self.assertEqual(len(calls), 24 // width + 1)
            for i in f.TASKS:
                self.assertEqual(sum(i in group for group in calls), 1 + (i // width == 7 // width))

    def test_oracle(self):
        for bad in ([], [[0, 1499]], [[0, 1500], [0, 1500]], [[1, 1000]]):
            with self.assertRaises(ValueError):
                f.accept([0], json.dumps(bad))

    def test_real_workers(self):
        self.assertEqual(f.run(4), f.run(4, True))

    def test_modal_half_physical_core_for_one_vcpu(self):
        self.assertAlmostEqual(f.estimate(1, False)["modal"], 744 * 0.000023045)

    def test_cost_reversal(self):
        for provider in ("floo", "modal", "e2b"):
            self.assertLess(f.estimate(4, False)[provider], f.estimate(1, False)[provider])
            self.assertGreater(f.estimate(4, True)[provider], f.estimate(1, True)[provider])
