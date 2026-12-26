# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Fetch one case using the released Python SDK against a local transport."""
from hashlib import sha256
from importlib.metadata import version
import unittest
from unittest.mock import patch

from floo_sandbox import Sandbox, wire


def read_case(client, index, attempt, case):
    # index is the app's authorized, pinned record. The caller supplies no path.
    if attempt != index["attempt"] or case not in index["cases"]:
        raise ValueError("unknown attempt or case")
    path, length, digest = index["cases"][case]
    sb = Sandbox.from_id(index["sandbox"], client=client)
    data = sb.filesystem.read_bytes(path)
    if len(data) != length or sha256(data).hexdigest() != digest:
        raise ValueError("result changed")
    return data


class Review(unittest.TestCase):
    def setUp(self):
        self.assertEqual(version("floo-sandbox"), "0.7.0")
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.calls = []
        self.files = {}
        self.index = {"sandbox": "synthetic-a", "attempt": 7, "cases": {}}
        for i in range(300):
            case = f"{i:03}"
            path = f"/work/attempt-7/{case}.txt"
            data = f"{case} {'FAIL' if i == 271 else 'PASS'}\n".encode()
            self.files[path] = data
            self.index["cases"][case] = path, len(data), sha256(data).hexdigest()
        self.client = wire.Remote(self.send)

    def send(self, operation, fields, body):
        self.assertEqual(fields["sandbox_id"], "synthetic-a")
        self.calls.append(operation)
        if operation == "session":
            return {}, b""
        if operation != "read":
            raise AssertionError(operation)
        self.assertEqual(fields["path"], "/work/attempt-7/271.txt")
        self.assertEqual(fields["offset"], 0)
        raw = self.files[fields["path"]]
        return {"whole": len(raw)}, raw[:fields["size"]]

    def test_only_requested_case(self):
        self.assertEqual(read_case(self.client, self.index, 7, "271"), b"271 FAIL\n")
        self.assertEqual(self.calls, ["session", "read"])

    def test_stale_attempt_and_user_path(self):
        for attempt, case in [(6, "271"), (7, "/work/attempt-7/271.txt"), (7, "300")]:
            with self.assertRaisesRegex(ValueError, "unknown"):
                read_case(self.client, self.index, attempt, case)
        self.assertEqual(self.calls, [])

    def test_same_length_replacement_and_short_read(self):
        for wrong in (b"271 PASS\n", b"271"):
            self.files["/work/attempt-7/271.txt"] = wrong
            with self.assertRaisesRegex(ValueError, "changed"):
                read_case(self.client, self.index, 7, "271")


if __name__ == "__main__":
    unittest.main(verbosity=2)
