# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Check command environment and volume commit requests with no remote execution."""
from importlib.metadata import version
import unittest
from unittest.mock import patch

from floo_sandbox import Sandbox, wire


class RuntimeRequests(unittest.TestCase):
    def setUp(self):
        self.assertEqual(version("floo-sandbox"), "0.7.0")
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.calls = []
        self.sb = Sandbox.from_id("local", client=wire.Remote(self.send))

    def send(self, op, fields, data):
        self.assertEqual(fields["sandbox_id"], "local")
        self.calls.append((op, fields))
        if op == "session":
            return {}, b""
        if op == "run":
            return {"process_id": "test", "chunks": [], "ended": True, "returncode": 0}, b""
        if op == "commit":
            return {"copied": 1}, b""
        raise AssertionError(op)

    def test_timezone_only_on_first_request(self):
        command = ("python3", "calendar_test.py")
        self.assertEqual(self.sb.exec(*command, env={"TZ": "Europe/London"}).wait(), 0)
        self.assertEqual(self.sb.exec(*command).wait(), 0)
        self.assertEqual([fields["env"] for op, fields in self.calls if op == "run"],
                         [{"TZ": "Europe/London"}, {}])

    def test_volume_commit_is_distinct_from_exit(self):
        self.assertEqual(self.sb.exec("python3", "checkpoint.py").wait(), 0)
        self.assertEqual([op for op, _ in self.calls], ["session", "run"])
        self.assertEqual(self.sb._experimental_commit_volumes(), 1)
        self.assertEqual([op for op, _ in self.calls], ["session", "run", "commit"])


if __name__ == "__main__":
    unittest.main()
