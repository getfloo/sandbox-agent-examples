import tempfile
import unittest
from pathlib import Path

import dispatch
import probe


class TestDispatch(unittest.TestCase):
    def test_real_pages_and_stale_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pages"
            probe.run(probe.Local, label="local", bundle=path)
            cases = dispatch.compare(path)["cases"]
            self.assertEqual(len(cases), 8)
            (path / "task-6.html").write_bytes(probe.expected(6, False))
            with self.assertRaises(probe.Mismatch):
                dispatch.compare(path)

    def test_slow_first(self):
        fixed, rolling = dispatch.schedule(waves=True), dispatch.schedule()
        self.assertEqual((fixed["all_correct_s"], fixed["all_released_s"]), (14, 15))
        self.assertEqual((rolling["all_correct_s"], rolling["all_released_s"]), (8, 9))
        self.assertEqual(fixed["waits_s"]["B"], [12, 12])
        self.assertEqual(rolling["waits_s"]["B"], [6, 6])

    def test_slow_last(self):
        for waves in (True, False):
            s = dispatch.schedule(waves=waves, slow=10)
            self.assertEqual((s["all_correct_s"], s["all_released_s"]), (14, 15))

    def test_customer_turns(self):
        s = dispatch.schedule(alternate=True)
        self.assertEqual(s["waits_s"]["A"], [0, 0, 3, 3, 3, 6, 6, 6])
        self.assertEqual(s["waits_s"]["B"], [0, 0])
        self.assertEqual(s["all_correct_s"], 8)
        for customer, ids in [("A", range(1, 9)), ("B", (9, 10))]:
            tasks = [r["task"] for r in s["rows"] if r["customer"] == customer]
            self.assertEqual(tasks, list(ids))

    def test_paced_admission(self):
        for waves, finish in [(True, 18), (False, 11)]:
            s = dispatch.schedule(waves=waves, spacing=1)
            self.assertEqual(s["all_correct_s"], finish)
            self.assertEqual(s["all_released_s"], finish + 1)

    def test_slot_and_rate_bounds_for_every_slow_task(self):
        for slow in probe.IDS:
            for waves in (False, True):
                for spacing in (0, 1, 4):
                    s = dispatch.schedule(slow=slow, spacing=spacing, waves=waves)
                    self.assertEqual(s["slot_seconds"], 36)
                    self.assertEqual([r["task"] for r in s["rows"]], list(probe.IDS))
                    release = [0] * 4
                    prev = -spacing
                    for row in s["rows"]:
                        slot = row["slot"] - 1
                        self.assertIn(slot, range(4))
                        self.assertGreaterEqual(row["wait_s"], release[slot])
                        self.assertGreaterEqual(row["wait_s"], prev + spacing)
                        release[slot] = row["release_s"]
                        prev = row["wait_s"]

    def test_uncertain_slot_stays_occupied(self):
        s = dispatch.schedule(lost=2)
        self.assertEqual(s["unconfirmed"], [2])
        self.assertEqual(s["all_correct_s"], 11)
        self.assertIsNone(s["all_released_s"])
        self.assertIsNone(s["slot_seconds"])
        self.assertEqual([r["task"] for r in s["rows"] if r["slot"] == 2], [2])
        fixed = dispatch.schedule(lost=2, waves=True)
        self.assertEqual(fixed["missing"], [5, 6, 7, 8, 9, 10])
        self.assertIsNone(fixed["all_correct_s"])

    def test_invalid_model(self):
        for kwargs in (dict(slow=0), dict(lost=11), dict(spacing=-1), dict(spacing=0.5)):
            with self.assertRaises(ValueError):
                dispatch.schedule(**kwargs)


if __name__ == "__main__":
    unittest.main()
