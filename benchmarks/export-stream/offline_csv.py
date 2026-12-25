"""Real Python client with local replies. Docker runs only the fixed transform."""
from importlib.metadata import version
import os
import subprocess
import unittest
from unittest.mock import patch

from floo_sandbox import App, Sandbox, carrier

SOURCE = b"account,cents\nA,125\nA,75\n"
EXPECTED = b"account,total\nA,200\n"
OUTPUT = "/work/result.csv"
LIMIT = 64
PROGRAM = r"""
import csv
from pathlib import Path
rows = list(csv.DictReader(Path("/work/input.csv").read_text().splitlines()))
if not rows or any(r["account"] != "A" for r in rows):
    raise ValueError("unexpected account")
total = sum(int(r["cents"]) for r in rows)
Path("/work/result.csv").write_text(f"account,total\nA,{total}\n")
"""


def transform(app):
    sb = Sandbox.create(app=app, block_network=True, timeout=120)
    try:
        sb.filesystem.write_bytes(SOURCE, "/work/input.csv")
        process = sb.exec("python3", "-c", PROGRAM, timeout=10)
        if process.wait() != 0:
            raise ValueError("failed command")
        # Only one writer, and it has exited. A stat cannot freeze a mutable file.
        info = sb.filesystem.stat(OUTPUT)
        if not info.is_file() or not 0 < info.size <= LIMIT:
            raise ValueError("refused before download")
        result = sb.filesystem.read_bytes(OUTPUT)
        if len(result) != info.size or result != EXPECTED:
            raise ValueError("unexpected bytes")
        return result
    finally:
        sb.terminate(wait=True)


def local_result():
    # Feed and collect files through stdin/stdout in the disposable test container.
    setup = """
import sys
from pathlib import Path
for interface in Path("/sys/class/net").iterdir():
    if interface.is_dir() and interface.name != "lo" and int((interface / "flags").read_text(), 16) & 1:
        raise RuntimeError("non-loopback interface up")
Path("/work/input.csv").write_bytes(sys.stdin.buffer.read())
"""
    collect = 'sys.stdout.buffer.write(Path("/work/result.csv").read_bytes())'
    return subprocess.run(
        ["docker", "run", "--rm", "--pull=never", "-i", "--network=none",
         "--read-only", "--tmpfs", "/work:size=1m", "python:3.12-bookworm",
         "python3", "-I", "-c", setup + PROGRAM + collect],
        input=SOURCE, stdout=subprocess.PIPE, check=True, timeout=30,
    ).stdout


class Download(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if version("floo-sandbox") != "0.7.0":
            raise RuntimeError("use floo-sandbox 0.7.0")
        cls.csv = local_result()
        if cls.csv != EXPECTED:
            raise RuntimeError("local transform failed")

    def setUp(self):
        self.seen = []
        self.payload = self.csv
        self.declared = len(self.csv)
        self.link = None
        self.code = 0
        with_env = patch.dict(os.environ, {"FLOO_API_KEY": "fixture",
                                          "FLOO_ORG_ID": "fixture",
                                          "FLOO_API_URL": "http://127.0.0.1:1"}, clear=True)
        for guard in (with_env, patch.object(carrier, "_asked", self.reply),
                      patch("socket.socket.connect", side_effect=AssertionError("offline"))):
            guard.start()
            self.addCleanup(guard.stop)
        self.app = App.lookup("fixture", create_if_missing=False)

    def reply(self, kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        if op in {"session", "direct"}:
            return {}, b""
        args, data = carrier.unpacked(body)
        if op == "app":
            return {"app_id": "demo"}, b""
        self.seen.append(op)
        if op == "create":
            self.assertEqual(args["network"], {"blocked": True})
            self.assertEqual(args["timeout"], 120)
            return {"sandbox_id": "local"}, b""
        self.assertEqual(args["sandbox_id"], "local")
        if op == "write":
            self.assertEqual((args["path"], data), ("/work/input.csv", SOURCE))
            return {}, b""
        if op == "run":
            self.assertEqual(args["args"], ["python3", "-c", PROGRAM])
            return dict(process_id="demo", chunks=[], ended=True,
                        timed_out=False, returncode=self.code), b""
        if op in {"lookup", "read"}:
            self.assertEqual(args["path"], OUTPUT)
            if op == "lookup":
                return {"entry": dict(kind="link" if self.link else "file", mode=420,
                                      size=self.declared, is_dir=False, link=self.link)}, b""
            return {"whole": len(self.payload)}, self.payload
        self.assertEqual(op, "terminate")
        return {"exit_code": 0}, b""

    def test_accepted(self):
        self.assertEqual(transform(self.app), EXPECTED)
        self.assertEqual(self.seen, ["create", "write", "run", "lookup", "read", "terminate"])

    def reject(self, reason, *file_calls):
        with self.assertRaisesRegex(ValueError, reason):
            transform(self.app)
        self.assertEqual(self.seen, ["create", "write", "run", *file_calls, "terminate"])

    def test_error(self):
        self.code = 1
        self.reject("failed command")

    def test_too_large(self):
        self.declared = LIMIT + 1
        self.reject("refused before download", "lookup")

    def test_link(self):
        self.link = "input.csv"
        self.reject("refused before download", "lookup")

    def test_wrong_account(self):
        self.payload = EXPECTED.replace(b"A,", b"B,")
        self.reject("unexpected bytes", "lookup", "read")

    def test_truncated(self):
        self.payload = EXPECTED[:-1]
        self.reject("unexpected bytes", "lookup", "read")

    def test_changed_after_stat(self):
        self.payload = EXPECTED + b"x" * LIMIT
        self.reject("unexpected bytes", "lookup", "read")

    def test_open_buffers_before_read(self):
        sb = Sandbox.create(app=self.app, block_network=True, timeout=120)
        try:
            with sb.open(OUTPUT, "rb") as file:
                self.assertEqual(self.seen, ["create", "lookup", "read"])
                self.assertEqual(file.read(1), b"a")
                self.assertEqual(self.seen.count("read"), 1)
        finally:
            sb.terminate(wait=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
