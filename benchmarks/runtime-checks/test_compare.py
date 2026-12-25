import unittest

from compare import cases, paired, summarize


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
