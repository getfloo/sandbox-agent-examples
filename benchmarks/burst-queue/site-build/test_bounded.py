import unittest

import bounded
import probe


class TestQueue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = bounded.run()

    def test_all_pages(self):
        s = self.result["summary"]
        self.assertEqual(s["requests"], 11)
        self.assertEqual(s["refused"], [7])
        self.assertEqual(s["waves"], [[1, 2, 3, 4], [5, 6, 8], [9, 10, 7]])
        self.assertEqual(s["cleanup_unconfirmed"], [])
        self.assertEqual(s["missing"], [])
        self.assertEqual(s["edited"]["n"], 10)
        for row in self.result["rows"]:
            expected = probe.expected(row["id"], True)
            self.assertEqual(row["edited_sha256"], probe.digest(expected))

    def test_wait_includes_refusal_until_readmission(self):
        s = self.result["summary"]
        rows = {r["id"]: r for r in self.result["rows"]}
        last = s["staging_ns"]
        delays = []
        for wave in s["waves"]:
            for i in wave:
                row = rows[i]
                start = row["requests"][-1]["at_ns"]
                self.assertLessEqual(last, start)
                self.assertLessEqual(start, row["first_valid_ns"])
                self.assertLessEqual(row["first_valid_ns"], row["verified_ns"])
                self.assertLessEqual(row["verified_ns"], row["closed_ns"])
                delays.append(start - s["staging_ns"])
            last = max(rows[i]["closed_ns"] for i in wave)
        self.assertEqual(s["queue"], probe.stats(delays))
        self.assertEqual(
            s["all_verified_ns"], max(r["verified_ns"] for r in rows.values())
        )
        self.assertEqual(s["last_close_ns"], last)
        self.assertEqual([a["refused"] for a in rows[7]["requests"]], [True, False])

    def test_no_retry(self):
        s = bounded.run(retry=False)["summary"]
        self.assertEqual(s["requests"], 10)
        self.assertEqual(s["missing"], [7])
        self.assertEqual(s["edited"]["n"], 9)
        self.assertEqual(s["queue"]["n"], 9)
        self.assertIsNone(s["all_verified_ns"])
        self.assertEqual(s["cleanup_unconfirmed"], [])

    def test_stage_once_and_close_all(self):
        work = {}

        class Watch(probe.Local):
            def __init__(self, task):
                super().__init__(task)
                work[task] = self
                self.commands = self.closes = 0

            def build(self):
                if len(work) != 10:
                    raise AssertionError("expected all workspaces before first command")
                self.commands += 1
                return super().build()

            def close(self):
                self.closes += 1
                super().close()

        bounded.run(factory=Watch)
        self.assertEqual(len(work), 10)
        for ws in work.values():
            self.assertEqual((ws.commands, ws.closes), (2, 1))
            self.assertFalse(ws.root.exists())

    def test_uncertain_command_is_not_retried(self):
        class LostReply(probe.Local):
            calls = 0

            def build(self):
                LostReply.calls += 1
                super().build()
                raise TimeoutError

        r = bounded.run(factory=lambda i: LostReply(i) if i == 2 else probe.Local(i))
        self.assertEqual(LostReply.calls, 1)
        self.assertEqual(r["summary"]["missing"], [2])
        self.assertEqual(r["rows"][1]["error"], "TimeoutError")

    def test_cleanup_failure_stops_new_waves(self):
        class LostClose(probe.Local):
            def close(self):
                super().close()
                raise TimeoutError

        result = bounded.run(factory=lambda i: LostClose(i) if i == 6 else probe.Local(i))
        s = result["summary"]
        self.assertEqual(s["cleanup_unconfirmed"], [6])
        self.assertEqual(s["missing"], [7, 9, 10])
        self.assertEqual(s["requests"], 8)
        self.assertIsNone(s["all_verified_ns"])

    def test_preparation_error_cleans_prior_workspaces(self):
        paths = []

        def fail(i):
            if i == 6:
                raise RuntimeError
            ws = probe.Local(i)
            paths.append(ws.root)
            return ws

        with self.assertRaises(RuntimeError):
            bounded.run(factory=fail)
        self.assertEqual(len(paths), 5)
        self.assertFalse(any(p.exists() for p in paths))


if __name__ == "__main__":
    unittest.main()
