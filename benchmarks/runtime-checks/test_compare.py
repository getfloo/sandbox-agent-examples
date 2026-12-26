import unittest

from fractions import Fraction

from compare import by_customer, hour, cases, paired, summarize


class Deadline(unittest.TestCase):
    def setUp(self):
        self.alone, self.mixed, self.expected = cases()

    def test_p95_hides_missing_results(self):
        a, b = paired(self.alone, self.mixed, self.expected, 50)
        self.assertEqual((a["on_time"], a["submit_through_check"], a["queue_all_admitted"]),
                         (24, 45, 8))
        self.assertEqual((b["on_time"], b["late"], b["failed"], b["total"]), (20, 1, 3, 24))
        self.assertEqual((b["admitted"], b["queue_all_admitted"]), (23, 60))
        self.assertEqual((b["correct"], b["queue"], b["submit_through_check"]), (21, 4, 30))

    def test_boundary_from_submission(self):
        self.assertEqual(summarize(self.alone, self.expected, 45)["on_time"], 24)
        self.assertEqual(summarize(self.alone, self.expected, 44)["on_time"], 0)

    def test_no_admissions(self):
        rows = [dict(self.mixed[-1], case=i) for i in self.expected]
        report = summarize(rows, self.expected)
        self.assertEqual(report["failed"], 24)
        self.assertIsNone(report["queue_all_admitted"])
        self.assertIsNone(report["submit_through_check"])

    def test_invalid_failed_row(self):
        for change in (dict(run=1), dict(result="unverified"), dict(submit=-1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                rows = self.mixed.copy()
                rows[22] = dict(rows[22], **change)
                summarize(rows, self.expected)

    def test_missing_or_duplicate_case(self):
        for rows in (self.mixed[:-1], self.mixed + self.mixed[:1]):
            with self.assertRaises(ValueError):
                summarize(rows, self.expected)

    def test_changed_schedule(self):
        for rows in (self.mixed[::-1], self.mixed[:-1] + [dict(self.mixed[-1], submit=1)]):
            with self.assertRaises(ValueError):
                paired(self.alone, rows, self.expected, 50)


class Customers(unittest.TestCase):
    def setUp(self):
        self.alone, self.mixed, self.expected = cases()
        self.owners = {i: "A" if i < 20 else "B" for i in self.expected}

    def report(self):
        return by_customer(self.alone, self.mixed, self.expected, self.owners, 50)

    def test_all_misses_in_one_customer(self):
        reports = self.report()
        before, after = reports["B"]
        self.assertEqual((before["on_time"], after["on_time"], after["total"]), (4, 0, 4))
        self.assertEqual((after["correct"], after["submit_through_check"]), (1, 90))
        self.assertEqual(reports["A"][1]["on_time"], 20)

    def test_same_pool_metrics_can_hide_different_victims(self):
        original = summarize(self.mixed, self.expected)
        for a, b in zip(range(4), range(20, 24)):
            left, right = self.mixed[a], self.mixed[b]
            moved = self.expected[a] if right["result"] == self.expected[b] else right["result"]
            self.mixed[a] = dict(right, case=a, result=moved)
            self.mixed[b] = dict(left, case=b, result=self.expected[b])
        self.assertEqual(summarize(self.mixed, self.expected), original)
        self.assertEqual(self.report()["B"][1]["on_time"], 4)

    def test_no_correct_output(self):
        self.mixed[20]["result"] = "wrong"
        self.assertIsNone(self.report()["B"][1]["submit_through_check"])

    def test_missing_and_extra_owners(self):
        for key, value in [(24, "A"), (23, "")]:
            with self.assertRaises(ValueError):
                by_customer(self.alone, self.mixed, self.expected,
                            {**self.owners, key: value}, 50)
        del self.owners[23]
        with self.assertRaises(ValueError):
            self.report()

    def test_hour(self):
        self.assertEqual(hour(5), tuple(map(Fraction, ["0.0020625", "0.00825", "0.0103125"])))
        self.assertEqual(hour(290), tuple(map(Fraction, ["0.019875", "0.00825", "0.028125"])))
        self.assertEqual(hour(0)[0], Fraction("0.00175"))
        for seconds in (-1, 291, True):
            with self.assertRaises(ValueError):
                hour(seconds)
