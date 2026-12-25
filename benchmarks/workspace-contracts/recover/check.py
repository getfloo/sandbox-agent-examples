"""Run the published Python SDK against a synthetic transport only."""
import hashlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from importlib.metadata import version
from pathlib import Path
from unittest.mock import Mock, patch

from floo_sandbox import App, Sandbox, carrier, exception, wire

from seats import SCHEMA, confirm_closed, record, reopen, reserve, retire

DATA = b"approved revision 7"
SHA = hashlib.sha256(DATA).hexdigest()


class Replay(unittest.TestCase):
    def setUp(self):
        self.assertEqual(version("floo-sandbox"), "0.7.0")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "owners.sqlite"
        self.sql(SCHEMA + """
          INSERT INTO members VALUES ('alice','north'), ('amy','north'), ('bob','south');
        """)
        self.client = wire.Remote(carrier.floo("synthetic", "https://example.invalid"))
        self.app = App("studio", "app-id", self.client)
        self.calls = []
        self.drop = None
        self.losses = 1
        self.exit_code = None
        self.active = {}
        self.data = DATA
        self.revoke_on_read = False
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("no network")))
        self.enterContext(patch.object(carrier.Kept, "answer", side_effect=self.reply))

    def sql(self, statement):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(statement)

    def reply(self, path, body, headers, **_kwargs):
        # Version-specific transport seam. These replies do not measure hosted behavior.
        call = path.split("/")[-1]
        fields, _ = carrier.unpacked(body)
        self.calls.append((call, fields.get("sandbox_id")))
        payload = b""
        if call == "create":
            name = fields["name"]
            self.assertNotIn(name, self.active)
            self.assertNotIn("idempotency_key", fields)
            self.assertNotIn("idempotency-key", {key.lower() for key in headers})
            self.assertEqual(headers["Content-Type"], "application/octet-stream")
            self.active[name] = "sb-" + str(len(self.calls))
            result = {"sandbox_id": self.active[name]}
        elif call == "session":
            result = {}
        elif call == "app":
            result = {"app_id": "app-id"}
        elif call == "named":
            machine = self.active.get(fields["name"])
            result = ({"sandbox_id": machine} if machine else
                      {"error": {"raised": "NotFoundError", "message": "no active match"}})
        elif call == "wait":
            result = {"exit_code": self.exit_code}
        elif call == "read":
            self.assertEqual(fields["path"], "/work/checkpoint.txt")
            if self.revoke_on_read:
                self.sql("DELETE FROM members WHERE subject='alice'")
            result, payload = {"whole": len(self.data)}, self.data
        elif call == "terminate":
            name = next(n for n, machine in self.active.items() if machine == fields["sandbox_id"])
            del self.active[name]
            result = {"exit_code": 0}
        else:
            self.fail(f"unexpected call {call}")
        if self.drop == call:
            self.losses -= 1
            if self.losses == 0:
                self.drop = None
            raise TimeoutError("simulated lost response")
        response = Mock(status=200)
        response.read.return_value = carrier.packed(result, payload)
        return nullcontext(response)

    def create(self, name, request="r1"):
        box = Sandbox.create(app=self.app, name=name, cpu=1, memory=512, timeout=600)
        record(self.path, "alice", request, name, box.object_id, SHA)
        return box.object_id

    def by_id(self, machine):
        return Sandbox.from_id(machine, client=self.client)

    def test_competing_members_and_restart(self):
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(reserve, self.path, who, "r1") for who in ("alice", "amy")]
        names = list(filter(None, (j.result() for j in jobs)))
        self.assertEqual(len(names), 1)
        machine = self.create(names[0])
        self.assertIsNone(reserve(self.path, "amy", "different"))
        self.assertIsNotNone(reserve(self.path, "bob", "r1"))
        # Every access reopens SQLite. Reconstruct a fresh client with no saved handle.
        self.client = wire.Remote(carrier.floo("synthetic", "https://example.invalid"))
        self.assertEqual(reopen(self.path, "amy", "r1", self.by_id), DATA)
        self.assertEqual(self.calls[-3:], [("session", machine), ("wait", machine), ("read", machine)])

    def test_fresh_process(self):
        # The child only receives the database path. Its transport serves the known fixture.
        machine = self.create(reserve(self.path, "alice", "r1"))
        response = subprocess.check_output(
            [sys.executable, "-B", __file__, "restart", str(self.path)], text=True, timeout=15
        )
        self.assertEqual(response.strip(), machine)

    def test_denied_before_lookup_and_again_before_return(self):
        self.create(reserve(self.path, "alice", "r1"))
        before = list(self.calls)
        for subject in ("bob", None):
            for action in (reopen, retire):
                with self.assertRaises(PermissionError):
                    action(self.path, subject, "r1", self.by_id)
        self.assertEqual(self.calls, before)
        self.revoke_on_read = True
        with self.assertRaises(PermissionError):
            reopen(self.path, "alice", "r1", self.by_id)

    def test_missing_identity_or_reassignment(self):
        with self.assertRaises(PermissionError):
            reserve(self.path, None, "r1")
        self.create(reserve(self.path, "alice", "r1"))
        self.sql("UPDATE members SET customer='south' WHERE subject='alice'")
        before = list(self.calls)
        with self.assertRaises(PermissionError):
            reopen(self.path, "alice", "r1", self.by_id)
        self.assertEqual(self.calls, before)
        self.assertEqual(reopen(self.path, "amy", "r1", self.by_id), DATA)

    def test_missing_create_reply_and_reused_name(self):
        name = reserve(self.path, "alice", "r1")
        self.drop = "create"
        with self.assertRaises(exception.ConnectionError):
            self.create(name)
        self.assertIsNone(reserve(self.path, "alice", "r1"))
        self.assertIsNone(reserve(self.path, "amy", "r2"))
        # Only the transport knows the original ID. Simulate termination and later reuse.
        original = self.active.pop(name)
        with self.assertRaises(exception.NotFoundError):
            Sandbox.from_name("studio", name, client=self.client)
        self.active[name] = "sb-other"
        candidate = Sandbox.from_name("studio", name, client=self.client)
        self.assertNotEqual(candidate.object_id, original)
        before = list(self.calls)
        for action in (reopen, retire):
            with self.assertRaises(PermissionError):
                action(self.path, "alice", "r1", self.by_id)
        self.assertEqual(self.calls, before)
        self.assertEqual(sum(c == "create" for c, _ in self.calls), 1)
        self.assertIsNone(reserve(self.path, "alice", "r3"))

    def test_one_lost_session_reply(self):
        self.drop = "session"
        self.create(reserve(self.path, "alice", "r1"))
        self.assertEqual([call for call, _ in self.calls], ["create", "session", "session"])

    def test_all_session_replies_lost(self):
        self.losses = 3
        self.drop = "session"
        with self.assertRaises(exception.ConnectionError):
            self.create(reserve(self.path, "alice", "r1"))
        self.assertEqual([call for call, _ in self.calls], ["create", "session", "session", "session"])
        self.assertIsNone(reserve(self.path, "alice", "r1"))
        with self.assertRaises(PermissionError):
            reopen(self.path, "alice", "r1", self.by_id)

    def test_closed_slot_and_stale_callbacks(self):
        old = reserve(self.path, "alice", "r1")
        first = self.create(old)
        retire(self.path, "alice", "r1", self.by_id)
        self.assertIsNone(reserve(self.path, "alice", "r1"))
        new = reserve(self.path, "alice", "r2")
        self.assertNotEqual(old, new)
        second = self.create(new, "r2")
        self.assertNotEqual(first, second)
        with self.assertRaises(ValueError):
            record(self.path, "alice", "r1", old, first, SHA)
        with self.assertRaises(ValueError):
            confirm_closed(self.path, "alice", "r1", first)
        with self.assertRaises(PermissionError):
            retire(self.path, "alice", "r1", self.by_id)
        self.assertEqual(reopen(self.path, "alice", "r2", self.by_id), DATA)
        self.assertEqual([i for c, i in self.calls if c == "terminate"], [first])

    def test_unknown_termination_keeps_quota(self):
        self.create(reserve(self.path, "alice", "r1"))
        self.drop = "terminate"
        with self.assertRaises(exception.ConnectionError):
            retire(self.path, "alice", "r1", self.by_id)
        self.assertIsNone(reserve(self.path, "amy", "r2"))
        with self.assertRaises(PermissionError):
            retire(self.path, "alice", "r1", self.by_id)

    def test_digest_and_finished_handle(self):
        self.create(reserve(self.path, "alice", "r1"))
        self.data = b"other revision"
        with self.assertRaisesRegex(ValueError, "wrong checkpoint"):
            reopen(self.path, "alice", "r1", self.by_id)
        self.exit_code = 0
        with self.assertRaisesRegex(ValueError, "unavailable"):
            reopen(self.path, "alice", "r1", self.by_id)
        self.assertEqual(self.calls[-1][0], "wait")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "restart":
        replay = Replay()
        try:
            replay.setUp()
            replay.path = Path(sys.argv[2])
            replay.assertEqual(reopen(replay.path, "alice", "r1", replay.by_id), DATA)
            replay.assertEqual([c for c, _ in replay.calls], ["session", "wait", "read"])
            print(replay.calls[0][1])
        finally:
            replay.doCleanups()
    else:
        unittest.main(verbosity=2)
