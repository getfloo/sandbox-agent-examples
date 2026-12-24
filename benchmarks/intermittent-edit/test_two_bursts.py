import unittest
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from two_bursts import LocalWorkspace, controller, floo, repair, sprite, vercel


class TwoBursts(unittest.TestCase):
    def test_exact_repair(self):
        with TemporaryDirectory() as temp:
            repair(LocalWorkspace(Path(temp)))

    def test_false_green(self):
        fake = Mock()
        fake.test.return_value = (0, "3 cases passed\n", "")
        with self.assertRaisesRegex(ValueError, "original boundary"):
            repair(fake)

    def test_attached_time_cannot_exceed_the_gap(self):
        self.assertEqual(floo(2, 5), floo(2, 2))
        self.assertEqual(floo(50, 0), floo(0, 0))
        self.assertEqual(1000 * floo(50, 5), F("0.171875"))

    def test_default_and_tuned_order_at_one_dollar_per_credit(self):
        self.assertLess(floo(50, 5), sprite(30, F("0.3")))
        self.assertGreater(floo(50, 0), sprite(10, F("0.3")))
        self.assertEqual(sprite(30, F("0.3")) * 3600, F("0.6475"))
        self.assertEqual(sprite(50, F("0.3")), sprite(60, F("0.3")))
        with self.assertRaises(ValueError):
            sprite(9, F("0.3"))

    def test_vercel_includes_one_creation(self):
        self.assertEqual(vercel(), F("3.824") / 3600 + F("0.0000006"))

    def test_worker_break_even(self):
        self.assertLess(controller(16)[0], controller(16)[2])
        self.assertEqual(controller(17)[0], controller(17)[2])
        self.assertGreater(controller(18)[0], controller(18)[2])
        with self.assertRaises(ValueError):
            controller(1)

    def test_loop_counts_standby_during_both_tests(self):
        combined, lite, split = controller(50)
        self.assertEqual(1000 * lite, F("0.15"))
        self.assertEqual(1000 * split, F("0.321875"))
        self.assertEqual(1000 * combined, F("0.425"))


if __name__ == "__main__":
    unittest.main()
