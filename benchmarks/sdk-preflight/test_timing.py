"""Use the pinned SDK with fake replies and a real local counter in separate processes."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from floo_sandbox import carrier


class Timing(unittest.TestCase):
    def reply(self, kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        args, data = carrier.unpacked(body)
        if op == "app":
            self.assertEqual(args, {"name": "fixture", "create_if_missing": False})
            return {"app_id": "demo"}, b""
        if op == "create":
            self.assertEqual(args["timeout"], 300)
            self.assertEqual(args["keep_warm"], 5)
            return {"sandbox_id": "local"}, b""
        self.assertEqual(args["sandbox_id"], "local")
        if op in {"session", "direct"}:
            return {}, b""
        work = Path(self.work) / "work"
        if op == "write":
            self.assertEqual(args["path"], "/work/counter.txt")
            self.assertEqual(data, b"0")
            work.mkdir()
            (work / "counter.txt").write_bytes(data)
            return {}, b""
        if op == "terminate":
            self.terminated += 1
            return {"exit_code": 0}, b""
        self.assertEqual(op, "run")
        self.assertEqual(args["workdir"], "/work")
        self.assertEqual(args["timeout"], 30)
        self.assertEqual(args["args"][:2], ["python3", "-c"])
        if self.failure == "reset":
            (work / "counter.txt").write_text("0")
        result = subprocess.run([sys.executable, "-I", "-c", args["args"][2]],
                                cwd=work, capture_output=True, timeout=5, check=True)
        out = result.stdout
        return dict(process_id="one", chunks=[[1, len(out)]], ended=True,
                    returncode=7 if self.failure == "exit" else 0), out

    def exercise(self, failure, message=None):
        self.terminated, self.failure = 0, failure
        stdout = StringIO()
        with (tempfile.TemporaryDirectory() as self.work,
              patch.dict(os.environ, FLOO_SANDBOX_APP="fixture"),
              patch.object(carrier, "_asked", self.reply),
              patch("time.sleep") as wait, redirect_stdout(stdout)):
            if message:
                with self.assertRaisesRegex(RuntimeError, message):
                    runpy.run_path("timing.py")
            else:
                runpy.run_path("timing.py")
                self.assertEqual([s.split()[0] for s in stdout.getvalue().splitlines()],
                                 ["local", "1", "2"])
            if failure == "exit":
                wait.assert_not_called()
            else:
                wait.assert_called_once_with(20)
        self.assertEqual(self.terminated, 1)

    def test_saved_counter(self):
        self.exercise(None)

    def test_fresh_disk(self):
        self.exercise("reset", "expected 2, exit 0, got '1'")

    def test_bad_exit(self):
        self.exercise("exit", "exit 7, got '1'")


if __name__ == "__main__":
    unittest.main()
