"""Exercise the published Python client. Replace the last hop before HTTP."""
from contextlib import redirect_stdout
from io import StringIO
import os
import runpy
import subprocess
import sys
import unittest
from unittest.mock import patch

from floo_sandbox import carrier


class FirstCommand(unittest.TestCase):
    def reply(self, kept, path, body, headers, *, waits):
        self.assertEqual(headers["X-Floo-Org-Id"], "org-test")
        self.assertEqual(headers["Authorization"], "Bearer local-test")
        op = path.split("/")[-1]
        if op == "direct":
            return {}, b""
        self.calls.append(op)
        args, data = carrier.unpacked(body)
        if op == "app":
            self.assertEqual(args, {"name": "fixture-" + self.case, "create_if_missing": True})
            return {"app_id": "demo"}, b""
        if op == "create":
            self.assertEqual(args["app_id"], "demo")
            self.assertEqual(args["timeout"], 600)
            if self.case == "create":
                raise RuntimeError("create failed")
            return {"sandbox_id": "local"}, b""
        self.assertEqual(args["sandbox_id"], "local")
        if op == "session":
            if self.case == "session":
                raise RuntimeError("lost session reply")
            return {}, b""
        if op == "write":
            self.assertEqual(args["path"], "/work/answer.py")
            self.assertEqual(data, b"print(6 * 7)\n")
            if self.case == "write":
                raise RuntimeError("write failed")
            self.source = data
            return {}, b""
        if op == "run":
            self.assertEqual(args["timeout"], 30)
            self.assertEqual(args["args"], ["python3", "/work/answer.py"])
            result = subprocess.run([sys.executable, "-I", "-"], input=self.source,
                                    capture_output=True, check=True, timeout=5)
            out = b"41\n" if self.case == "wrong" else result.stdout
            return dict(process_id="one", chunks=[[1, len(out)]], ended=True,
                        timed_out=self.case == "timeout",
                        returncode=7 if self.case == "nonzero" else 0), out
        self.assertEqual(op, "terminate")
        if self.case == "cleanup":
            raise RuntimeError("terminate failed")
        return {"exit_code": 0}, b""

    def check_case(self, case, error):
        self.case, self.calls = case, []
        stdout = StringIO()
        with (patch.object(carrier, "_asked", self.reply), redirect_stdout(stdout),
              patch.dict(os.environ, FLOO_SANDBOX_APP="fixture-" + case)):
            if error:
                with self.assertRaisesRegex(RuntimeError, error):
                    runpy.run_path("first.py")
            else:
                runpy.run_path("first.py")
        expected = ["app", "create"]
        if case != "create":
            expected.append("session")
        if case not in ("session", "create"):
            expected.append("write")
            if case != "write":
                expected.append("run")
            expected.append("terminate")
        self.assertEqual(self.calls, expected)
        self.assertEqual(stdout.getvalue(), "42\n" if case == "pass" else "")

    def test_missing_name(self):
        with patch.dict(os.environ, FLOO_SANDBOX_APP=""), patch.object(carrier, "_asked") as send:
            with self.assertRaisesRegex(ValueError, "Set FLOO_SANDBOX_APP"):
                runpy.run_path("first.py")
            send.assert_not_called()

    def test_first_command(self):
        for case, error in {"pass": None, "create": "create failed", "write": "write failed",
                            "session": "lost session reply",
                            "wrong": "exit 0, got '41'", "nonzero": "exit 7, got '42'",
                            "timeout": "exit -1", "cleanup": "terminate failed"}.items():
            with self.subTest(case=case):
                self.check_case(case, error)


if __name__ == "__main__":
    unittest.main(verbosity=2)
