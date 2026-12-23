import unittest
from gap import compare


class Gap(unittest.TestCase):
    def test_equal_work(self):
        self.assertEqual(compare(), {'keep_credits_per_pass': '0.001187500000',
                                     'short_credits_per_pass': '0.000973958333',
                                     'lower_modeled_cost': 'short'})

    def test_restart_threshold(self):
        self.assertEqual(compare(extra=19)['lower_modeled_cost'], 'short')
        self.assertEqual(compare(extra=20)['lower_modeled_cost'], 'keep')
        self.assertEqual(compare(gap=19, extra=5)['lower_modeled_cost'], 'tie')

    def test_no_detach(self):
        self.assertEqual(compare(gap=5, extra=20, worker='0.01')['lower_modeled_cost'], 'tie')

    def test_worker_and_pass_rate(self):
        self.assertEqual(compare(worker='0.00022')['lower_modeled_cost'], 'keep')
        self.assertEqual(compare(short_passes=82)['lower_modeled_cost'], 'keep')
        self.assertEqual(compare(short_passes=83)['lower_modeled_cost'], 'short')
        self.assertIsNone(compare(short_passes=0)['lower_modeled_cost'])
        self.assertIsNone(compare(kept_passes=0)['keep_credits_per_pass'])

    def test_invalid(self):
        for args in [dict(extra=-1), dict(gap=-2), dict(worker="nan"), dict(short_passes=101)]:
            with self.assertRaises(ValueError):
                compare(**args)
