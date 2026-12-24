import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from artifact import (OLD, WINNER, SCOPE, digest, download, model, publish,
                      reclaim, replay, start, upload)


class ResultTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.a = start(self.root)
        upload(self.a, WINNER)

    def accept(self, data=WINNER, tick=1):
        return publish(self.root, self.a, digest(data), lambda: tick)

    def test_both_interleavings(self):
        for first in (True, False):
            self.assertEqual(replay(first), digest(WINNER))

    def test_lost_ack_and_changed_staging(self):
        receipt = self.accept()
        self.assertEqual(self.accept(tick=11), receipt)
        upload(self.a, OLD)
        with self.assertRaisesRegex(ValueError, "unapproved"):
            self.accept()
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.accept(OLD)
        self.assertEqual(download(self.root, SCOPE), WINNER)

    def test_deadline_rechecked_after_copy(self):
        with self.assertRaisesRegex(ValueError, "lost ownership"):
            self.accept(tick=10)
        with self.assertRaises(LookupError):
            download(self.root, SCOPE)

    def test_cannot_reclaim_after_acceptance(self):
        self.accept()
        with self.assertRaises(ValueError):
            reclaim(self.root, self.a, 10)

    def test_wrong_customer_job_or_revision(self):
        self.accept()
        for i in range(3):
            wrong = list(SCOPE)
            wrong[i] += "-other"
            with self.assertRaises(LookupError):
                download(self.root, wrong)

    def test_crash_leaves_unpublished_copy(self):
        def crash():
            raise RuntimeError("stopped")
        with self.assertRaises(RuntimeError):
            publish(self.root, self.a, digest(WINNER), lambda: 1, crash)
        self.assertEqual(len(list((self.root / "private").iterdir())), 1)
        with self.assertRaises(LookupError):
            download(self.root, SCOPE)
        self.accept()
        self.assertEqual(download(self.root, SCOPE), WINNER)

    def test_same_size_wrong_bytes_and_missing_object(self):
        path = self.root / "private" / self.accept()
        self.assertEqual(len(OLD), len(WINNER))
        path.write_bytes(OLD)
        with self.assertRaisesRegex(ValueError, "damaged"):
            download(self.root, SCOPE)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            download(self.root, SCOPE)

    def test_model(self):
        self.assertAlmostEqual(model(210), 0.00169504, places=8)
        self.assertAlmostEqual(model(220), 0.00172856, places=8)


if __name__ == "__main__":
    unittest.main()
