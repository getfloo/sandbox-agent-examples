from collections import Counter
from random import Random
import unittest

from pace import Bucket, retry_at, simulate, summarize


class Pacing(unittest.TestCase):
    def test_bucket_is_not_a_slot_limit(self):
        tokens = Bucket(rate=5, capacity=2)
        self.assertEqual([tokens.take(t) for t in (0, 0, 0, 199, 200, 800, 800, 800)],
                         [True, True, False, False, True, True, True, False])
        with self.assertRaises(ValueError):
            tokens.take(100)

    def test_paced(self):
        result, events = simulate()
        self.assertEqual(result["last_correct_ms"], 20899)
        self.assertEqual(result["arrival_ms"]["p95"], 19894)
        self.assertEqual([e["sent_ms"] for e in events], list(range(0, 20000, 200)))
        self.assertEqual(sum(e["recovered"] for e in events), 1)
        self.assertEqual(result["known_boxes"], 100)
        self.assertEqual(result["known_busy_ms"], 104950)
        self.assertEqual(result["known_warm_ms"], 100000)

    def test_bounded_retries_and_jitter(self):
        result, events = simulate(paced=False)
        self.assertEqual(result["outcomes"], {"correct": 15, "rejected": 270})
        self.assertEqual(result["known_boxes"], 15)
        self.assertIsNone(result["last_correct_ms"])
        self.assertEqual(max(Counter(e["job"] for e in events).values()), 3)
        delays = {e["retry_at_ms"] - e["sent_ms"] for e in events if "retry_at_ms" in e}
        self.assertGreater(len(delays), 1)
        self.assertTrue(all(1000 <= d <= 1100 for d in delays))
        self.assertEqual(events, simulate(paced=False)[1])

    def test_missing_hint_backoff(self):
        for attempt, base in enumerate((250, 500, 1000, 2000, 4000, 4000), start=1):
            self.assertIn(retry_at(0, attempt, None, Random(3)), range(base, base+101))
        with self.assertRaises(ValueError):
            retry_at(0, 1, -1, Random(3))

    def test_late_billed_once(self):
        result, events = simulate(slots=4)
        self.assertEqual(result["outcomes"], {"correct": 48, "late": 3})
        self.assertEqual(result["never_sent"], 49)
        self.assertEqual(result["known_boxes"], 51)
        self.assertEqual(result["known_warm_ms"], 51000)
        self.assertIsNone(result["last_correct_ms"])
        holds = []
        for e in events:
            holds = [t for t in holds if t > e["sent_ms"]]
            holds.append(e["release_ms"])
            self.assertLessEqual(len(holds), 4)

    def test_unresolved_create(self):
        result, events = simulate(unknown=True)
        self.assertEqual([e["status"] for e in events if e["job"] == 4], ["unknown"])
        self.assertEqual(result["missing"], [4])
        self.assertEqual(result["known_boxes"], 99)
        self.assertIsNone(result["credits_per_correct"])
        self.assertIsNone(result["last_correct_ms"])

    def test_deadline_and_no_result(self):
        result, events = simulate(deadline=1)
        self.assertEqual(result["outcomes"], {"late": 1})
        self.assertEqual(result["never_sent"], 99)
        self.assertIsNone(result["credits_per_correct"])
        self.assertGreater(result["known_vm_credits"], 0)
        self.assertEqual(len(events), 1)

    def test_bad_digest_duplicate_and_reused_id(self):
        result, events = simulate(wrong=5)
        self.assertEqual(result["missing"], [5])
        for invalid in (events + [events[0]],
                        [events[0], dict(events[1], sandbox=events[0]["sandbox"])],
                        [dict(events[5], status="correct")]):
            with self.assertRaises(ValueError):
                summarize(invalid, 25000)

    def test_early_retry(self):
        _, events = simulate(paced=False)
        event = next(r for r in events if "retry_at_ms" in r)
        event["retry_at_ms"] = event["sent_ms"] + 999
        with self.assertRaises(ValueError):
            summarize(events, 25000)


if __name__ == "__main__":
    unittest.main()
