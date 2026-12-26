# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Exercise the released client with a scripted transport. No guest or network."""
import asyncio
from hashlib import sha256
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
            if self.case == "race":
                progress = b"started\nPASS setup\nanswer: 4"
                return {"process_id": "job", "chunks": [[1, len(progress)]], "ended": False}, progress
            return {"process_id": "job", "chunks": [[1, 8]], "ended": False}, b"started\n"
        if op == "output":
            after = fields["after"]
            if self.case == "slow" and after <= 20:
                return {"chunks": [[1, len(BLOCK)]], "ended": False}, BLOCK
            self.pending.set()
            if not self.release.wait(10):
                raise AssertionError("controller did not release reader")
            if self.case == "race":
                # Command finished before teardown. Final output arrives without a newline.
                return {"chunks": [[1, 1]], "ended": True, "returncode": 0}, b"2"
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


def decide(journal, owner, attempt, outcome):
    """App policy. Use the authenticated owner, current attempt and server-side verdict."""
    with closing(sqlite3.connect(journal)) as db, db:
        return db.execute(
            "UPDATE job SET outcome=? WHERE owner=? AND attempt=? AND outcome='running'",
            (outcome, owner, attempt),
        ).rowcount == 1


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

    def race(self, stop_first):
        command = self.start("race")
        with closing(sqlite3.connect(self.journal)) as db, db:
            db.execute("CREATE TABLE job(owner, attempt PRIMARY KEY, outcome)")
            db.execute("INSERT INTO job VALUES ('alice', ?, 'running')", (ID,))
        self.assertFalse(decide(self.journal, "bob", ID, "stopped"))
        self.assertFalse(decide(self.journal, "alice", "old", "stopped"))

        async def disconnect():
            lines = aiter(command.stdout)
            self.assertEqual(await anext(lines), "PASS setup\n")
            waiting = asyncio.create_task(anext(lines))
            await asyncio.sleep(0)  # let the reader wait for the rest of the line
            self.assertFalse(waiting.done())
            waiting.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await waiting

        asyncio.run(disconnect())
        self.assertIsNone(command.poll())
        self.assertNotIn("terminate", self.backend.calls)
        if stop_first:
            self.assertTrue(decide(self.journal, "alice", ID, "stopped"))
            self.assertEqual(stop(ID, ID, self.controller, self.journal), 137)
        else:
            self.backend.release.set()

        # Same live handle. Neither the progress line nor a partial answer is a result.
        self.assertTrue(self.backend.done.wait(10))
        tail = command.stdout.read()
        self.assertEqual(tail, "answer: 42")
        self.assertEqual(command.wait(), 0)
        self.assertEqual(decide(self.journal, "alice", ID, "passed"), not stop_first)
        self.assertFalse(decide(self.journal, "alice", ID, "stopped"))
        # Cleanup is necessary even when the result wins.
        self.assertEqual(stop(ID, ID, self.controller, self.journal), 137)
        self.assertEqual(self.backend.calls.count("terminate"), 1)
        self.assertEqual(self.backend.calls.count("run"), 1)
        with closing(sqlite3.connect(self.journal)) as db:
            result, = db.execute("SELECT outcome FROM job").fetchone()
        self.assertEqual(result, "stopped" if stop_first else "passed")
        print(f"{result}: command 0, machine 137, {tail}, one cleanup")

    def test_stop_before_result(self):
        self.race(True)

    def test_result_before_stop(self):
        self.race(False)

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

    def test_command_deadline(self):
        calls = []

        def send(op, fields, data):
            self.assertEqual(fields["sandbox_id"], ID)
            calls.append(op)
            if op == "session":
                return {}, b""
            if op == "run":
                self.assertEqual(fields["timeout"], 3)
                return {"process_id": "test", "chunks": [], "ended": True,
                        "timed_out": True, "returncode": -9}, b""
            if op == "wait":
                return {"exit_code": None}, b""
            if op == "terminate":
                return {"exit_code": 137}, b""
            raise AssertionError(op)

        # One owned disposable job. Keep a preview on a different Agent Computer.
        job = Sandbox.from_id(ID, client=wire.Remote(send))
        try:
            command = job.exec("python3", "test.py", timeout=3)
            status = command.wait()
            self.assertEqual(status, -1)
            machine = job.poll()
            self.assertIsNone(machine)
        finally:
            ended = job.terminate(wait=True)
        self.assertEqual(ended, 137)
        self.assertEqual(calls.count("terminate"), 1)
        print("scripted command", status, "machine before cleanup", machine,
              "machine after cleanup", ended)

    def test_unread_pipes(self):
        # A scripted sender feeds two binary streams. No reader runs until wait returns.
        finished = threading.Event()

        def send(op, fields, data):
            if op == "session":
                return {}, b""
            if op == "run":
                return {"process_id": "compile", "chunks": [], "ended": False}, b""
            if op == "output":
                index = fields["after"]
                if index == 128:
                    return {"chunks": [], "ended": True, "returncode": 0}, b""
                if not 0 <= index < 128:
                    raise AssertionError(index)
                tag = 1 + index % 2
                chunk = bytes([tag, index // 2]) * 32768
                return {"chunks": [[tag, len(chunk)]], "ended": False}, chunk
            if op == "forget":
                finished.set()
                return {}, b""
            raise AssertionError(op)

        sb = Sandbox.from_id(ID, client=wire.Remote(send))
        proc = sb.exec("compiler", text=False, timeout=30)
        self.assertTrue(finished.wait(10))
        self.assertEqual(proc.wait(), 0)
        for tag, stream in enumerate((proc.stdout, proc.stderr), 1):
            expected, actual, size = sha256(), sha256(), 0
            for index in range(64):
                expected.update(bytes([tag, index]) * 32768)
            for chunk in stream:
                actual.update(chunk)
                size += len(chunk)
            self.assertEqual(size, 4194304)
            self.assertEqual(actual.digest(), expected.digest())
            print("SDK stream", tag, "verified after exit", size)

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


class SavedProject(unittest.TestCase):
    """Fixture inventory comes from the app, never from customer-supplied IDs."""

    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.journal = Path(self.enterContext(tempfile.TemporaryDirectory())) / "controller.db"
        self.files = {"editor": b"print(42)\\n", ID: b""}
        self.bound = {"editor": ("alice", "saved"), ID: ("alice", "test-7")}
        self.digest = sha256(self.files["editor"]).digest()
        self.calls = []

    def send(self, op, fields, data):
        target = fields["sandbox_id"]
        self.calls.append((target, op))
        if op == "session":
            return {}, b""
        if op in ("read", "write"):
            self.assertEqual(fields["path"], "/work/main.py")
            if op == "read":
                return {"whole": len(self.files[target])}, self.files[target]
            self.files[target] = data
            return {}, b""
        if op == "wait":
            return {"exit_code": None}, b""
        if op == "terminate":
            del self.files[target]
            return {"exit_code": 137}, b""
        raise AssertionError(op)

    def stage(self, target):
        # Trusted mapping already identifies the disposable test for this owner.
        if self.bound.get(target) != ("alice", "test-7"):
            raise PermissionError("wrong destination")
        transport = wire.Remote(self.send)
        try:
            editor = Sandbox.from_id("editor", client=transport)
            scratch = Sandbox.from_id(target, client=transport)
            source = editor.filesystem.read_bytes("/work/main.py")
            if sha256(source).digest() != self.digest:
                raise ValueError("edit after approval")
            scratch.filesystem.write_bytes(source, "/work/main.py")
            if scratch.filesystem.read_bytes("/work/main.py") != source:
                raise ValueError("copy mismatch")
            # Simulate an edit in the original after the copy and a stop before exec.
            self.files["editor"] = b"print(43)\\n"
            return source
        finally:
            self.assertEqual(stop(target, target, transport, self.journal), 137)

    def test_editor_survives_scratch_cleanup(self):
        self.assertEqual(self.stage(ID), b"print(42)\\n")
        self.assertEqual(self.files, {"editor": b"print(43)\\n"})
        self.assertEqual([pair for pair in self.calls if pair[0] == "editor"],
                         [("editor", "session"), ("editor", "read")])
        self.assertNotIn("run", [op for _, op in self.calls])

    def test_same_size_edit_before_copy(self):
        self.files["editor"] = b"print(43)\\n"
        with self.assertRaisesRegex(ValueError, "after approval"):
            self.stage(ID)
        self.assertEqual(self.files, {"editor": b"print(43)\\n"})
        self.assertNotIn((ID, "write"), self.calls)

    def test_reject_editor_as_destination(self):
        with self.assertRaises(PermissionError):
            self.stage("editor")
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
