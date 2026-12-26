# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Inspect the client calls for a disposable sync test. No service calls."""
from importlib.metadata import version
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from floo_sandbox import App, Sandbox, carrier
from floo_sandbox.exception import SandboxFilesystemError

PROGRAM = Path(__file__).with_name("mobile_sync.py").read_bytes()
TARGET = "/work/mobile_sync.py"


def check_sync(app):
    sb = Sandbox.create(app=app, block_network=True, timeout=120)
    try:
        sb.filesystem.write_bytes(PROGRAM, TARGET)
        return sb.exec("python3", "-IB", TARGET, timeout=30).wait()
    finally:
        sb.terminate(wait=True)


class Client(unittest.TestCase):
    def setUp(self):
        self.assertEqual(version("floo-sandbox"), "0.7.0")
        self.enterContext(patch.dict(os.environ, {"FLOO_API_KEY": "fixture", "FLOO_ORG_ID": "test",
                                                  "FLOO_API_URL": "http://127.0.0.1:1"}, clear=True))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.enterContext(patch.object(carrier, "_asked", self.respond))
        self.app = App.lookup("fixture")
        self.events = []

    def respond(self, kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        if op in {"session", "direct"}:
            return {}, b""
        fields, data = carrier.unpacked(body)
        if op == "app":
            return {"app_id": "test"}, b""
        self.events.append(op)
        if op == "create":
            self.assertEqual(fields["network"], {"blocked": True})
            self.assertEqual(fields["timeout"], 120)
            return {"sandbox_id": "one"}, b""
        self.assertEqual(fields["sandbox_id"], "one")
        if op == "write":
            self.assertEqual((fields["path"], data), (TARGET, PROGRAM))
            if self.exit_code is None:
                raise IOError("staging failed")
            return {}, b""
        if op == "run":
            self.assertEqual(fields["args"], ["python3", "-IB", TARGET])
            self.assertEqual(fields["timeout"], 30)
            return dict(process_id="test", chunks=[], ended=True,
                        timed_out=False, returncode=self.exit_code), b""
        self.assertEqual(op, "terminate")
        return {"exit_code": 0}, b""

    def test_command(self):
        for code in (0, 1):
            self.events.clear()
            self.exit_code = code
            self.assertEqual(check_sync(self.app), code)
            self.assertEqual(self.events, ["create", "write", "run", "terminate"])

    def test_staging_failure(self):
        self.exit_code = None
        with self.assertRaisesRegex(SandboxFilesystemError, "staging failed"):
            check_sync(self.app)
        self.assertEqual(self.events, ["create", "write", "terminate"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
