import hashlib
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import recover


class TestRebuild(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.lock = self.work / "requirements.txt"
        self.lock.write_bytes(recover.LOCK)

    def test_new_branch_head_and_missing_install(self):
        log = io.StringIO()
        with redirect_stdout(log):
            recover.replay()
        self.assertEqual(log.getvalue().splitlines(), [
            "Same workspace: 9.9 -> 10.0, fresh process passed",
            "Replacement: patch applied, packaging missing",
            "PASS: packaging 25.0 restored offline, result 10.0",
        ])

    def test_changed_lock(self):
        self.lock.write_bytes(b"packaging>=25.0\n")
        with patch("recover.run") as run, self.assertRaisesRegex(recover.Invalid, "lock changed"):
            recover.install(self.work, sys.executable, self.work)
        run.assert_not_called()

    def test_missing_wheel(self):
        with self.assertRaisesRegex(recover.Invalid, "missing wheel"):
            recover.check_inputs(self.work, self.work)

    def test_changed_wheel(self):
        (self.work / recover.WHEEL).write_bytes(b"unexpected")
        with patch("recover.run") as run, self.assertRaisesRegex(recover.Invalid, "wheel changed"):
            recover.install(self.work, sys.executable, self.work)
        run.assert_not_called()

    def test_changed_patch(self):
        diff = self.work / "repair.diff"
        diff.write_bytes(b"changed")
        expected = hashlib.sha256(b"saved").digest()
        with patch("recover.run") as run, self.assertRaisesRegex(recover.Invalid, "patch changed"):
            recover.apply_patch(self.work, diff, expected)
        run.assert_not_called()

    def test_old_result_even_with_exit_zero(self):
        (self.work / "latest.py").write_bytes(recover.BASE)
        with self.assertRaisesRegex(recover.Invalid, "wrong release"):
            recover.verify(self.work, sys.executable)


if __name__ == "__main__":
    unittest.main()
