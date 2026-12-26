# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Public Python client plus a simulated child service. No worker or VM starts."""
from hashlib import sha256
from importlib.metadata import version
import unittest
from unittest.mock import patch

from floo_sandbox import App, Sandbox, wire

LIMIT = 16
DATA = b"42\n"


class Controller:
    """Reserve capacity before sending. This example serializes one worker's decisions."""
    def __init__(self, client):
        self.client = client
        self.app = App.lookup("batch", client=client)
        self.slots = {}
        self.archive = {}

    def start(self, attempt):
        if attempt in self.slots or attempt in self.archive:
            raise ValueError("attempt reused")
        if len(self.slots) >= LIMIT:
            raise RuntimeError("queue")
        self.slots[attempt] = None  # also reserve a start with a missing reply
        self.slots[attempt] = Sandbox.create(
            app=self.app, client=self.client, timeout=600, cpu=1, memory=512
        )

    def save(self, attempt, expected):
        child = self.slots[attempt]
        data = child.filesystem.read_bytes("/work/result.txt")
        if sha256(data).digest() != expected:
            raise ValueError("wrong file")
        # The dict stands in for a confirmed external write, outside the child.
        self.archive[attempt] = data
        child.terminate(wait=True)
        if child.poll() is not None:
            del self.slots[attempt]


class Children(unittest.TestCase):
    def setUp(self):
        self.assertEqual(version("floo-sandbox"), "0.7.0")
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.creates = []
        self.ended = set()
        self.output = DATA
        self.confirm = True
        self.client = wire.Remote(self.send)
        self.control = Controller(self.client)

    def send(self, op, fields, data):
        if op == "app":
            return {"app_id": "fixture"}, b""
        if op == "create":
            self.creates.append(fields)
            return {"sandbox_id": f"child-{len(self.creates)}"}, b""
        key = fields["sandbox_id"]
        if op == "session":
            return {}, b""
        if op == "read":
            self.assertEqual(fields["path"], "/work/result.txt")
            return {"whole": len(self.output)}, self.output
        if op == "terminate":
            if not self.confirm:
                raise TimeoutError("lost cleanup reply")
            self.ended.add(key)
            return {"exit_code": 137}, b""
        if op == "wait":
            return {"exit_code": 137 if key in self.ended else None}, b""
        raise AssertionError(op)

    def test_timeout_requests(self):
        # Capture three client requests. A mock reply cannot prove server acceptance.
        for options in ({}, {"timeout": None}, {"timeout": 600}):
            child = Sandbox.create(client=self.client, app=self.control.app, **options)
            child.terminate(wait=True)
        self.assertNotIn("timeout", self.creates[0])
        self.assertIsNone(self.creates[1]["timeout"])
        self.assertEqual(self.creates[2]["timeout"], 600)

    def test_memory_request(self):
        child = Sandbox.create(app=self.control.app, client=self.client, timeout=600,
                               cpu=2, memory=8192)
        self.assertEqual(self.creates[0]["cpu"], [2, 2])
        self.assertEqual(self.creates[0]["memory"], [8192, 8192])
        child.terminate(wait=True)

    def test_slots(self):
        for i in range(16):
            self.control.start(i)
        with self.assertRaisesRegex(RuntimeError, "queue"):
            self.control.start(16)
        self.assertEqual(len(self.creates), 16)
        self.control.save(0, sha256(DATA).digest())
        self.control.start(16)
        self.assertEqual(self.control.archive, {0: DATA})
        self.assertEqual(self.ended, {"child-1"})
        self.assertEqual(len(self.creates), 17)
        self.assertEqual(len(self.control.slots), 16)

    def test_pending_start(self):
        self.control.slots[42] = None
        for i in range(15):
            self.control.start(i)
        with self.assertRaisesRegex(RuntimeError, "queue"):
            self.control.start(15)
        self.assertEqual(len(self.creates), 15)

    def test_changed_before_archive(self):
        self.control.start(7)
        self.output = b"43\n"
        with self.assertRaisesRegex(ValueError, "wrong file"):
            self.control.save(7, sha256(DATA).digest())
        self.assertFalse(self.control.archive)
        self.assertFalse(self.ended)

    def test_unconfirmed_cleanup(self):
        self.control.start(7)
        self.confirm = False
        with self.assertRaisesRegex(TimeoutError, "lost cleanup"):
            self.control.save(7, sha256(DATA).digest())
        self.assertEqual(self.control.archive, {7: DATA})
        self.assertIn(7, self.control.slots)
        with self.assertRaisesRegex(ValueError, "reused"):
            self.control.start(7)
        self.assertEqual(len(self.creates), 1)


if __name__ == "__main__":
    unittest.main()
