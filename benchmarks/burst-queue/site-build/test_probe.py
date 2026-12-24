import copy
import tempfile
from pathlib import Path
import time
import unittest

import probe


class Broken(probe.Local):
    def __init__(self, task, fault):
        super().__init__(task)
        self.fault = fault
        self.calls = 0

    def build(self):
        self.calls += 1
        if self.calls == 2:
            if self.fault == "code":
                return 1, b"built 7 1001\n"
            if self.fault == "stale":
                return 0, b"built 7 1001\n"
            if self.fault == "other":
                self.write("index.html", probe.expected(6, True))
                return 0, b"built 7 1001\n"
        return super().build()

    def read(self, name):
        if name == "input.json" and self.fault == "source":
            return b"changed"
        return super().read(name)

    def close(self):
        super().close()
        if self.fault == "cleanup":
            raise TimeoutError("example")


def one(fault):
    return probe.attempt(lambda task: Broken(task, fault), 7, 0, time.monotonic_ns())


class TestBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = probe.run(probe.Local, label="local")["rows"]

    def test_complete(self):
        s = probe.summarize(self.rows)
        self.assertEqual(s["initial"]["n"], 10)
        self.assertEqual(s["edited"]["n"], 10)
        self.assertEqual(s["all_verified_ns"], s["edited"]["max_ns"])
        self.assertEqual(s["cleanup_unconfirmed"], [])
        self.assertEqual(len({r["edited_sha256"] for r in self.rows}), 10)

    def test_boundary(self):
        self.assertIn(b"<td>5000</td><td>599</td>", probe.expected(7, False))
        self.assertIn(b"<td>5000</td><td>0</td>", probe.expected(7, True))

    def test_stale_after_success_never_completes_the_batch(self):
        rows = copy.deepcopy(self.rows)
        rows[6] = one("stale")
        self.assertEqual(rows[6]["error"], "artifact")
        s = probe.summarize(rows)
        self.assertEqual(s["initial"]["n"], 10)
        self.assertEqual(s["edited"]["n"], 9)
        self.assertIsNone(s["all_verified_ns"])
        self.assertEqual(s["missing"], [7])

    def test_failed_or_foreign_output(self):
        for fault, expected in [
            ("code", "command"),
            ("other", "artifact"),
            ("source", "source changed"),
        ]:
            row = one(fault)
            self.assertEqual(row["error"], expected)
            self.assertNotIn("verified_ns", row)
            self.assertEqual(row["cleanup"], "ok")

    def test_unconfirmed_cleanup_is_separate(self):
        rows = copy.deepcopy(self.rows)
        rows[6] = one("cleanup")
        result = probe.summarize(rows)
        self.assertIsNotNone(result["all_verified_ns"])
        self.assertEqual(result["cleanup_unconfirmed"], [7])

    def test_refused_admission(self):
        def refuse(task):
            raise TimeoutError("do not log this text")

        row = probe.attempt(refuse, 7, 0, time.monotonic_ns())
        self.assertEqual(row["stage"], "create")
        self.assertEqual(row["error"], "TimeoutError")
        self.assertEqual(row["cleanup"], "unconfirmed")
        self.assertNotIn("first_valid_ns", row)

    def test_bad_receipts(self):
        for field, value in [
            ("id", 1),
            ("verified_ns", -1),
            ("edited_sha256", "wrong"),
            ("error", "timeout"),
        ]:
            rows = copy.deepcopy(self.rows)
            rows[6][field] = value
            with self.assertRaises(ValueError):
                probe.summarize(rows)

    def test_percentiles(self):
        self.assertEqual(probe.stats([])["p95_ns"], None)
        self.assertEqual(
            probe.stats(range(1, 11)),
            dict(n=10, first_ns=1, p50_ns=5, p95_ns=10, max_ns=10),
        )

    def test_bundle_outlives_workspaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pages"
            result = probe.run(probe.Local, label="local", bundle=path)
            probe.check_bundle(path)
            self.assertNotIn("_page", result["rows"][0])
            (path / "task-7.html").write_bytes(probe.expected(7, False))
            with self.assertRaises(probe.Mismatch):
                probe.check_bundle(path)

    def test_incomplete_batch_withholds_bundle(self):
        def start(task):
            return Broken(task, "stale") if task == 7 else probe.Local(task)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pages"
            result = probe.run(start, label="local", bundle=path)
            self.assertIsNone(result["summary"]["all_verified_ns"])
            self.assertFalse(path.exists())

    def test_gap(self):
        for bad in [-1, float("nan"), float("inf"), 121]:
            with self.assertRaises(ValueError):
                probe.run(probe.Local, label="local", gap=bad)


if __name__ == "__main__":
    unittest.main()
