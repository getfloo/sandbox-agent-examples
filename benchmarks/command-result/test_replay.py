import tempfile
import unittest
from pathlib import Path

from replay import BROKEN, LIMIT, decide, inspect_result, response, run


class TestResult(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.fixed = BROKEN.replace(b"6 + 7", b"6 * 7")

    def success(self):
        return run(self.root, "job", self.fixed)

    def check(self, reply, receipt):
        return decide(reply, receipt, self.root, "job", self.fixed)

    def test_misleading_pass(self):
        reply, receipt = run(self.root, "job", BROKEN)
        data = reply["structuredContent"]
        self.assertTrue(data["stdout"].endswith("PASS\n"))
        self.assertEqual(data["exit_code"], 1)
        self.assertEqual(decide(reply, receipt, self.root, "job", BROKEN), "failed")

    def test_independent_tails(self):
        full = b"a" * LIMIT
        self.assertFalse(response(0, full, full)["truncated"])
        for a, b in ((b"x" + full, full), (full, b"x" + full)):
            data = response(0, a, b)
            self.assertTrue(data["truncated"])
            self.assertEqual(data["stdout"], full.decode())
            self.assertEqual(data["stderr"], full.decode())

    def test_timeout_and_signal(self):
        for code, timeout, expected in [(-1, True, "timeout"), (137, False, "failed")]:
            self.assertEqual(inspect_result({"isError": False, "structuredContent":
                                             response(code, b"", b"", timeout)}), expected)

    def test_tool_error_or_missing_field(self):
        for reply in ({"isError": True, "structuredContent": response(0, b"", b"")},
                      {"isError": False, "structuredContent": {"exit_code": 0}}, {}):
            self.assertEqual(inspect_result(reply), "reconcile")

    def test_reconcile_original_once(self):
        reply, receipt = self.success()
        self.assertEqual(self.check(None, receipt), "reconcile")
        self.assertEqual(self.check(reply, receipt), "accepted")
        with self.assertRaises(FileExistsError):
            self.success()

    def test_cannot_reconstruct_raw_logs_from_tail(self):
        reply, receipt = self.success()
        self.assertTrue(reply["structuredContent"]["truncated"])
        self.assertEqual(receipt["streams"]["out"][0], 1048602)
        self.assertNotEqual(reply["structuredContent"]["stderr"].encode(),
                            (self.root / "job/err").read_bytes())
        self.assertEqual(self.check(reply, receipt), "accepted")
        with (self.root / "job/out").open("r+b") as f:
            f.write(b"X")  # same length, hidden before the tail
        self.assertEqual(self.check(reply, receipt), "incomplete")

    def test_missing_artifact(self):
        reply, receipt = self.success()
        (self.root / "job/err").unlink()
        self.assertEqual(self.check(reply, receipt), "incomplete")

    def test_foreign_receipt_or_stale_source(self):
        reply, receipt = self.success()
        for change in (dict(attempt="other"), dict(command=["other"]),
                       dict(revision="old"), dict(exit_code=1)):
            self.assertEqual(self.check(reply, dict(receipt, **change)), "incomplete")
        (self.root / "job/check.py").write_bytes(BROKEN)
        self.assertEqual(self.check(reply, receipt), "incomplete")
