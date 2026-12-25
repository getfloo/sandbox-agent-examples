from decimal import Decimal as D
import unittest
from unittest.mock import patch

from hour import amount, calculate, run, timeline
from argparse import ArgumentTypeError


class AgentHour(unittest.TestCase):
    def setUp(self):
        self.trace = list(timeline())
        self.report = calculate(self.trace)

    def test_verified_files(self):
        run(self.trace)
        self.assertEqual(len({r["sha256"] for r in self.trace}), 12)
        self.assertEqual([r["result"] for r in self.trace],
                         [f"{5000+i} 3 passed" for i in range(1, 13)])

    def test_wrong_zero_exit(self):
        with patch("hour.subprocess.run") as execute:
            execute.return_value.stdout = "wrong result"
            with self.assertRaisesRegex(ValueError, "wrong revision"):
                run(self.trace)
            self.assertEqual(execute.call_count, 1)

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            calculate(self.trace[:-1])

    def test_budget(self):
        self.assertEqual(self.report["seconds"],
                         dict(cpu=720, tests=360, warm=60, detached=3180,
                              sprite=1080, e2b_edit_to_end=1800))
        self.assertEqual(self.report["seconds"]["cpu"] / (2*3600), 0.10)
        self.assertEqual(self.trace[0]["edit"], 120)
        self.assertEqual(self.trace[-1]["detach"], 3575)

    def test_vm_components_and_controls(self):
        v = self.report["floo_credits"]
        self.assertEqual(v["cpu"], D("0.009375"))
        self.assertEqual(v["memory"], D("0.007"))
        self.assertEqual(v["cpu"] + v["memory"], v["test_vm"])
        self.assertEqual(v["test_vm"], D("0.016375"))
        self.assertEqual(v["always_attached"], D("0.08925"))
        self.assertEqual(v["steady_cpu"], D("0.0825"))
        self.assertEqual(calculate(list(timeline(warm=0)))["floo_credits"]["test_vm"], D(".015"))

    def test_clip_warm_tail(self):
        self.assertEqual(calculate(list(timeline(warm=270)))["seconds"]["warm"], 3000)

    def test_competitor_components(self):
        self.assertEqual(self.report["usd_per_session"],
                         dict(upstash_active=D(".02"), upstash_fixed=D(".0111"),
                              sprite=D(".03395"), e2b_running=D(".1656"), e2b_window=D(".0828")))

    def test_memory_changes_choice(self):
        self.assertEqual(calculate(self.trace, sprite_gib=D("1"))["usd_per_session"]["sprite"],
                         D(".0142625"))
        g = self.report["sprite_break_even_gib_at_one_dollar_per_credit"]
        self.assertEqual(round(g, 4), D("1.3219"))
        self.assertEqual(round(calculate(self.trace, sprite_gib=g)["usd_per_session"]["sprite"], 6),
                         D(".016375"))

    def test_edit_and_command_share_one_wake(self):
        immediate = calculate(list(timeline(edit=240)))
        self.assertEqual(immediate["seconds"]["sprite"], 720)
        self.assertEqual(immediate["usd_per_session"]["e2b_window"], D(".01656"))
        self.assertEqual(immediate["floo_credits"], self.report["floo_credits"])
        self.assertEqual(calculate(list(timeline(edit=230)))["seconds"]["sprite"], 840)

    def test_worker_and_plan(self):
        self.assertEqual(self.report["floo_credits"]["lite"], D(".00765"))
        self.assertEqual(calculate(self.trace, worker_seconds=0)["floo_credits"]["lite"], D(".0075"))
        self.assertEqual(self.report["month"]["floo_credits"], D(".057425"))
        self.assertEqual(self.report["month"]["pro_usd"], 25)
        self.assertIsNone(self.report["month"]["pro_plus_model_usd"])
        month = calculate(self.trace, sessions=1000, other=D(4), inference=D(50))["month"]
        self.assertEqual(month["pro_usd"], D("28.0584"))
        self.assertEqual(month["pro_usd_per_pass"], D(".0280584"))
        self.assertEqual(month["pro_plus_model_usd"], D("78.0584"))

    def test_invalid_inputs(self):
        for params in (dict(edit=241), dict(warm=-1)):
            with self.assertRaises(ValueError):
                list(timeline(**params))
        for params in (dict(sessions=0), dict(sprite_gib=0), dict(inference=-1),
                       dict(other=-1), dict(worker_seconds=3601), dict(gib_months=-1)):
            with self.assertRaises(ValueError):
                calculate(self.trace, **params)
        for v in ("abc", "NaN", "inf"):
            with self.assertRaises(ArgumentTypeError):
                amount(v)


if __name__ == "__main__":
    unittest.main()
