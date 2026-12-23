import unittest
from deadline import compare


class Deadlines(unittest.TestCase):
    def test_same_work_different_capacity(self):
        result = compare()
        self.assertEqual(result['lowest_covered_plan'], 'Pro')
        plans = result['plans']
        self.assertEqual([r['last_result_s'] for r in plans], [127495, 7995, 1995])
        self.assertEqual({r['test_vm_credits'] for r in plans}, {'1.811562500'})
        self.assertEqual({r['attempts'] for r in plans}, {1020})
        self.assertEqual({r['passed'] for r in plans}, {1000})

    def test_last_result_deadline(self):
        self.assertEqual(compare(deadline=127495)['lowest_covered_plan'], 'Starter')
        self.assertEqual(compare(deadline=127494)['lowest_covered_plan'], 'Pro')
        self.assertEqual(compare(deadline=7994)['lowest_covered_plan'], 'Team')
        self.assertIsNone(compare(deadline=1994)['lowest_covered_plan'])

    def test_reserved_workers(self):
        result = compare(reserved=8)
        self.assertEqual(result['lowest_covered_plan'], 'Team')
        self.assertFalse(result['plans'][0]['fits'])
        self.assertEqual(result['plans'][1]['last_result_s'], 15995)
        self.assertIsNone(compare(reserved=64)['lowest_covered_plan'])

    def test_ten_minute_burst(self):
        args = dict(jobs=100, seconds=300, deadline=600, fail_first=0)
        self.assertIsNone(compare(**args)['lowest_covered_plan'])
        self.assertEqual(compare(**args)['plans'][2]['last_result_s'], 605)
        self.assertEqual(compare(warm=0, **args)['lowest_covered_plan'], 'Team')

    def test_credits_and_duration(self):
        result = compare(jobs=100, seconds=3600, warm=0, fail_first=0, deadline=360000)
        self.assertFalse(result['plans'][0]['within_credits'])
        self.assertTrue(result['plans'][0]['on_time'])
        self.assertEqual(result['lowest_covered_plan'], 'Pro')
        with self.assertRaises(ValueError):
            compare(seconds=3600, warm=1)
