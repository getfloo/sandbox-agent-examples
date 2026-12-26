"""Model VM compute credits for one CPU, two memory sizes and one bounded retry."""
import argparse
from fractions import Fraction
import unittest

CPU = Fraction("0.045")  # credits per vCPU-hour
RAM = Fraction("0.015")  # credits per GiB-hour


def attempt(gib, busy, warm):
    # Full CPU while busy, 0.25 vCPU while warm, configured memory throughout.
    return (CPU * (busy + Fraction(warm, 4)) + RAM * gib * (busy + warm)) / 3600


def compare(jobs=1000, retries=200, success=3, failed=3, warm=5):
    if not all(type(n) is int for n in (jobs, retries, success, failed, warm)):
        raise ValueError("use whole jobs and seconds")
    if not (0 <= retries <= jobs and min(jobs, success, failed) > 0 and warm >= 0):
        raise ValueError("check job count, failed attempts and seconds")
    small = attempt(Fraction(1, 2), success, warm)
    wasted = attempt(Fraction(1, 2), failed, warm)
    big = attempt(2, success, warm)
    # A known-size route is a lower bound when classification itself is free.
    routed = (jobs - retries) * small + retries * big
    return routed + retries * wasted, jobs * big, routed, (big - small) / (big + wasted - small)


class Costs(unittest.TestCase):
    def test_matched_totals(self):
        first, big, routed, threshold = compare()
        self.assertEqual(first * 3600, Fraction("337.5"))
        self.assertEqual(big * 3600, Fraction("431.25"))
        self.assertEqual(routed * 3600, Fraction("287.25"))
        self.assertEqual(threshold, Fraction(48, 115))

    def test_switch(self):
        for n, cheaper in ((417, True), (418, False)):
            first, big, _, _ = compare(retries=n)
            self.assertEqual(first < big, cheaper)
        first, big, _, _ = compare(jobs=115, retries=48)
        self.assertEqual(first, big)
        late, always, _, _ = compare(retries=500)
        self.assertGreater(late, always)
        early, larger, _, _ = compare(retries=500, failed=1)
        self.assertLess(early, larger)

    def test_no_retries_or_warm_time(self):
        first, _, routed, _ = compare(retries=0, warm=0)
        self.assertEqual(first, routed)
        self.assertEqual(first * 3600, Fraction("157.5"))

    def test_reject_invalid_counts(self):
        for args in (dict(jobs=0), dict(retries=1001), dict(retries=-1), dict(warm=-1),
                     dict(success=0), dict(failed=0), dict(retries=0.5)):
            with self.assertRaises(ValueError):
                compare(**args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true")
    for name, default in dict(jobs=1000, retries=200, success=3, failed=3, warm=5).items():
        parser.add_argument("--" + name, type=int, default=default)
    args = vars(parser.parse_args())
    if args.pop("test"):
        unittest.main(argv=["retry_cost.py"])
    try:
        first, big, routed, threshold = compare(**args)
    except ValueError as error:
        parser.error(str(error))
    print("Model only:", args, "success, failed and warm are seconds per attempt")
    print("attempts:", args["jobs"] + args["retries"], "small first,", args["jobs"], "always 2 GiB")
    for name, cost in (("512 MiB first", first), ("always 2 GiB", big), ("known sizes", routed)):
        print(f"{name}: {float(cost):.8f} credits, {float(cost / args['jobs']):.10f} per success")
    print(f"512 MiB first ties always 2 GiB at {float(threshold):.4%} retries per completed job")
