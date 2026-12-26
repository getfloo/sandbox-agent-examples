# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Exercise the released client with a scripted transport. No guest or network."""
import sqlite3
import tempfile
import threading
from contextlib import closing
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import unittest
from importlib.metadata import version
from unittest.mock import patch

from floo_sandbox import Sandbox, exception, wire
from floo_sandbox.exception import NotFoundError

ID = "owned-attempt-7"
BLOCK = b"x" * 65535 + b"\n"


def stop(owned, requested, client, journal):
    # One disposable machine ID per authorized attempt. Keep the claim on restart.
    if requested != owned:
        raise ValueError("stale attempt")
    sb = Sandbox.from_id(owned, client=client)
    code = sb.poll()
    if code is not None:
        return code
    with closing(sqlite3.connect(journal)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS stops (id TEXT PRIMARY KEY)")
        claimed = db.execute("INSERT OR IGNORE INTO stops VALUES (?)", (owned,)).rowcount
    if not claimed:
        return None  # Still unresolved. Even a crash before send needs investigation.
    try:
        return sb.terminate(wait=True)
    except exception.ConnectionError:
        # A missing reply alone cannot confirm that the job ended.
        code = Sandbox.from_id(owned, client=client).poll()
        if code is None:
            raise
        return code


class Fixture:
    def __init__(self, case):
        self.case = case
        self.pending = threading.Event()
        self.release = threading.Event()
        self.done = threading.Event()
        self.status = None
        self.calls = []

    def send(self, op, fields, data):
        if fields.get("sandbox_id") != ID:
            raise AssertionError("unexpected target")
        self.calls.append(op)
        if op == "session":
            return {}, b""
        if op == "run":
            if fields["timeout"] != 30:
                raise AssertionError("wrong timeout")
            return {"process_id": "job", "chunks": [[1, 8]], "ended": False}, b"started\n"
        if op == "output":
            after = fields["after"]
            if self.case == "slow" and after <= 20:
                return {"chunks": [[1, len(BLOCK)]], "ended": False}, BLOCK
            self.pending.set()
            if not self.release.wait(10):
                raise AssertionError("controller did not release reader")
            if self.case == "disconnect":
                raise exception.ConnectionError("output interrupted")
            return {"chunks": [[2, 5]], "ended": True,
                    "returncode": 0 if self.case == "slow" else 137}, b"done\n"
        if op == "wait":
            return {"exit_code": self.status}, b""
        if op == "terminate":
            if self.case == "unknown":
                raise exception.ConnectionError("no confirmation")
            self.status = 137
            self.release.set()
            raise exception.ConnectionError("lost termination reply")
        if op == "forget":
            self.done.set()
            return {}, b""
        raise AssertionError(op)


class Reader(unittest.TestCase):
    def setUp(self):
        self.assertEqual(version("floo-sandbox"), "0.7.0")
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))

    def start(self, case):
        self.journal = Path(self.enterContext(tempfile.TemporaryDirectory())) / "controller.db"
        self.backend = Fixture(case)
        self.addCleanup(self.backend.release.set)
        self.controller = wire.Remote(self.backend.send)
        sb = Sandbox.from_id(ID, client=wire.Remote(self.backend.send))
        command = sb.exec("python3", "-u", "test.py", bufsize=1, timeout=30)
        self.assertEqual(next(iter(command.stdout)), "started\n")
        self.assertTrue(self.backend.pending.wait(10))
        self.assertIsNone(command.poll())
        return command

    def test_slow_viewer(self):
        command = self.start("slow")
        # 20 full chunks have reached the SDK without the viewer taking the next line.
        self.assertEqual(self.backend.calls.count("output"), 21)
        self.backend.release.set()
        self.assertTrue(self.backend.done.wait(10))
        self.assertEqual(command.wait(), 0)
        self.assertEqual(command.stderr.read(), "done\n")
        self.assertEqual(list(command.stdout), [BLOCK.decode()] * 20)
        print("slow viewer: 1,310,720 bytes still readable")

    def test_close_and_cancel(self):
        command = self.start("cancel")
        command.stdout.close()
        self.assertIsNone(command.poll())
        self.assertNotIn("terminate", self.backend.calls)
        with self.assertRaisesRegex(ValueError, "stale"):
            stop(ID, "older-attempt", self.controller, self.journal)
        self.assertNotIn("terminate", self.backend.calls)
        viewer = threading.Event()

        def read_tail():
            viewer.set()
            return command.stderr.read()

        with ThreadPoolExecutor(max_workers=1) as pool:
            tail = pool.submit(read_tail)
            self.assertTrue(viewer.wait(10))
            self.assertFalse(tail.done())
            try:
                for _ in range(2):
                    self.assertEqual(stop(ID, ID, self.controller, self.journal), 137)
                self.assertEqual(tail.result(timeout=10), "done\n")
            finally:
                self.backend.release.set()
        self.assertTrue(self.backend.done.wait(10))
        self.assertEqual(self.backend.calls.count("terminate"), 1)
        self.assertEqual(self.backend.calls.count("run"), 1)
        print("close: still running, two stop requests reconciled after one lost reply")

    def test_unconfirmed_stop(self):
        self.start("unknown")
        with self.assertRaisesRegex(exception.ConnectionError, "no confirmation"):
            stop(ID, ID, self.controller, self.journal)
        self.assertEqual(self.backend.calls.count("terminate"), 1)
        self.assertEqual(self.backend.calls.count("run"), 1)
        self.backend.release.set()
        self.assertTrue(self.backend.done.wait(10))

    def test_restart_during_unconfirmed_stop(self):
        command = self.start("unknown")
        with self.assertRaises(exception.ConnectionError):
            stop(ID, ID, self.controller, self.journal)
        restarted = wire.Remote(self.backend.send)
        with self.assertRaisesRegex(ValueError, "stale"):
            stop("replacement", ID, restarted, self.journal)
        self.assertIsNone(stop(ID, ID, restarted, self.journal))
        self.backend.status = 0
        self.assertEqual(stop(ID, ID, restarted, self.journal), 0)
        self.backend.release.set()
        self.assertTrue(self.backend.done.wait(10))
        self.assertEqual(command.wait(), 137)
        self.assertEqual(self.backend.calls.count("terminate"), 1)
        self.assertEqual(self.backend.calls.count("run"), 1)
        print("restart: one stop, pending then machine 0, command 137")

    def test_lost_output(self):
        command = self.start("disconnect")
        self.backend.release.set()
        self.assertTrue(self.backend.done.wait(10))
        with self.assertRaises(NotFoundError):
            command.wait()
        self.assertIsNone(Sandbox.from_id(ID, client=self.controller).poll())
        self.assertEqual(self.backend.calls.count("run"), 1)
        self.assertEqual(stop(ID, ID, self.controller, self.journal), 137)
        print("lost output: command outcome unknown, original ID checked, no rerun")


if __name__ == "__main__":
    unittest.main()
