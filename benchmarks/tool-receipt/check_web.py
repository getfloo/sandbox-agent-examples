import unittest

from web_job import App, replay, request, work


class Embedded(unittest.TestCase):
    def test_live_requests(self):
        self.assertEqual(replay("valid").receipt, "1200")

    def test_fail_closed(self):
        for case in ("timeout", "wrong", "nonzero"):
            with self.subTest(case=case):
                self.assertIsNone(replay(case).receipt)

    def test_denied_job_never_runs(self):
        app = App()
        self.assertEqual(request(app, "bob", "POST")[0], 404)
        with self.assertRaises(ValueError):
            work(app, "valid", lambda proc: self.fail("started job"))
