import unittest
from plan import plan


class Planner(unittest.TestCase):
    def test_capacity(self):
        for used, waves in [(0, 2), (16, 3)]:
            stats, events = plan(reserved=used)
            self.assertEqual(stats['test_vm_credits'], '0.437500000')
            self.assertEqual(stats['last_result_s'], waves * 300)
            self.assertEqual(len(set(e[0] for e in events)), 100)
            for time in {e[2] for e in events}:
                self.assertLessEqual(sum(start <= time < release for _,_,start,_,release in events),
                                     64-used)

    def test_warm_retry(self):
        stats, events = plan(jobs=1000, limit=1, seconds=120, warm=5, fail_first=20)
        self.assertEqual((stats['attempts'], stats['passed']), (1020,1000))
        self.assertEqual(stats['test_vm_credits'], '1.811562500')
        self.assertEqual(stats['last_result_s'], 127495)
        self.assertEqual(stats['last_release_s'], 127500)
        self.assertEqual(len({(job, attempt) for job, attempt, *_ in events}), 1020)
        self.assertEqual([e[0] for e in events if e[1] == 2], list(range(20)))
        for first, second in zip(events, events[1:]):
            self.assertGreaterEqual(second[2], first[4])

    def test_failure_denominator(self):
        stats, _ = plan(fail_first=20, retry=False)
        self.assertEqual((stats['passed'], stats['failed']), (80,20))
        self.assertEqual(stats['per_pass'], '0.005468750000')
        self.assertIsNone(plan(fail_first=100, retry=False)[0]['per_pass'])

    def test_cpu_floor(self):
        self.assertEqual(plan(cpu='0'), plan(cpu='0.25'))
        self.assertEqual(plan(jobs=1000, seconds=120, cpu='0')[0]['test_vm_credits'],
                         '0.625000000')

    def test_invalid_inputs(self):
        for args in [dict(limit=1,reserved=1),dict(cpu='1.1'),dict(cpu='NaN'),
                     dict(fail_first=101),dict(warm=-1)]:
            with self.assertRaises(ValueError):
                plan(**args)
