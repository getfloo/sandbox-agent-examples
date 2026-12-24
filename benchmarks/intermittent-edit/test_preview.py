from pathlib import Path
import tempfile
import unittest

from preview import ORIGINAL, REPAIRED, preview, replay, request, revision, verified


class Preview(unittest.TestCase):
    def test_repair_requires_fresh_preview(self):
        replay()

    def test_result_and_identity_both_required(self):
        expected = {"revision": revision(REPAIRED), "shipping_cents": 0}
        self.assertTrue(verified(200, expected))
        self.assertFalse(verified(500, expected))
        self.assertFalse(verified(200, dict(expected, revision=revision(ORIGINAL))))
        self.assertFalse(verified(200, dict(expected, shipping_cents=599)))
        self.assertFalse(verified(200, dict(expected, shipping_cents=False)))
        self.assertFalse(verified(200, {}))

    def test_cleanup_even_if_review_fails(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "shipping.py"
        path.write_bytes(REPAIRED)
        with self.assertRaisesRegex(RuntimeError, "aborted"):
            with preview(path) as port:
                self.assertTrue(verified(*request(port)))
                raise RuntimeError("aborted")
        with self.assertRaises(ConnectionRefusedError):
            request(port)
