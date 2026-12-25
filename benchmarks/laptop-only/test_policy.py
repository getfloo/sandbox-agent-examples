"""Local regression cases with generated inputs only."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from demo import Approval, FILES, MAX_BYTES, digest, local_endpoint, prepare, run_local, stage
from parse import differences


class Inputs(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pins = {k: digest(v) for k, v in FILES.items()}
        for name, data in FILES.items():
            (self.root / name).write_bytes(data)

    def test_only_approved_files(self):
        (self.root / "meeting.txt").write_text("unrelated note")
        payload = stage(self.root, self.pins)
        self.assertNotIn(b"unrelated", payload)
        self.assertEqual(set(json.loads(payload)), set(FILES))
        self.assertEqual(differences(json.loads(payload)), {"B": 50})

    def test_unexpected_selection(self):
        for name in ("meeting.txt", "../receipts.csv", "/statement.csv"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                stage(self.root, {**self.pins, name: digest(b"")})

    def test_symlink_and_second_link(self):
        src = self.root / "receipts.csv"
        other = self.root / "other.csv"
        src.rename(other)
        src.symlink_to(other)
        with self.assertRaises(OSError):
            stage(self.root, self.pins)
        src.unlink()
        os.link(other, src)
        with self.assertRaises(ValueError):
            stage(self.root, self.pins)

    def test_changed_bytes(self):
        src = self.root / "receipts.csv"
        src.write_bytes(src.read_bytes().replace(b"1250", b"2250"))
        with self.assertRaises(ValueError):
            stage(self.root, self.pins)

    def test_size_even_with_matching_digest(self):
        data = b"x" * (MAX_BYTES + 1)
        (self.root / "statement.csv").write_bytes(data)
        with self.assertRaises(ValueError):
            stage(self.root, {**self.pins, "statement.csv": digest(data)})

    def test_missing_or_duplicate_record(self):
        data = json.loads(stage(self.root, self.pins))
        for rows in ("A,1250,note\n", "A,1250,note\nA,2450,note\n"):
            with self.assertRaises(ValueError):
                differences({**data, "statement.csv": "id,cents,memo\n" + rows})

    def test_remote_endpoints(self):
        for endpoint in ("ssh://example.invalid", "tcp://example.invalid:2376"):
            with self.assertRaises(ValueError):
                local_endpoint(endpoint)

    def test_override_stops_before_docker(self):
        for key in ("DOCKER_HOST", "DOCKER_CONTEXT"):
            with patch.dict(os.environ, {key: "test"}), patch("subprocess.run") as call:
                with self.assertRaises(ValueError):
                    run_local(b"unused", self.root)
                call.assert_not_called()


class SeparatePermission(unittest.TestCase):
    data = b'{"balanced":false}'
    approved = Approval(digest(data), "demo-review", "layout")

    def test_strict_always_holds(self):
        for policy in ("local-only", "", "unknown"):
            with self.assertRaises(PermissionError):
                prepare(policy, self.data, "demo-review", "layout", self.approved)

    def test_separate_authorization(self):
        self.assertEqual(prepare("reviewed-summary", self.data, "demo-review",
                                 "layout", self.approved), self.data)
        with self.assertRaises(PermissionError):
            prepare("reviewed-summary", self.data, "demo-review", "layout", None)

    def test_changed_summary_recipient_or_purpose(self):
        for data, who, why in ((b'{"balanced":true}', "demo-review", "layout"),
                               (self.data, "other", "layout"),
                               (self.data, "demo-review", "analysis")):
            with self.assertRaises(PermissionError):
                prepare("reviewed-summary", data, who, why, self.approved)

    def test_even_approved_bytes_must_match_shape(self):
        extra = b'{"balanced":false,"memo":"LOCAL-NAME"}'
        approval = Approval(digest(extra), "demo-review", "layout")
        with self.assertRaises(ValueError):
            prepare("reviewed-summary", extra, "demo-review", "layout", approval)
