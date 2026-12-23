import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import rollout

CLI = Path(rollout.__file__).resolve()


class RolloutTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def cli(self, action, db, *args, code=0):
        result = subprocess.run([sys.executable, str(CLI), action, str(db), "--episodes", "10", *args],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def test_restart_and_repeated_run(self):
        fresh = json.loads(self.cli("run", self.root / "fresh.db").stdout)
        resumed = self.root / "resumed.db"
        self.cli("run", resumed, "--interrupt-at", "7", code=75)
        self.assertIn("7/10 graded", self.cli("verify", resumed, code=1).stderr)
        recovered = json.loads(self.cli("run", resumed).stdout)
        self.assertEqual(recovered["attempts"], 11)
        self.assertEqual(fresh["attempts"], 10)
        self.assertEqual({**fresh, "attempts": 11}, recovered)
        self.assertEqual((recovered["valid_grades"], recovered["reward_one"], recovered["reward_zero"]), (10, 9, 1))
        self.assertEqual(recovered, json.loads(self.cli("run", resumed).stdout))
        self.assertEqual(recovered, json.loads(self.cli("verify", resumed).stdout))

    def test_committed_zero_survives_restart(self):
        path = self.root / "saved.db"
        self.cli("run", path, "--interrupt-after-commit", "7", code=75)
        self.assertIn("8/10 graded", self.cli("verify", path, code=1).stderr)
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT reward FROM grades WHERE episode=7").fetchone(), (0,))
        recovered = json.loads(self.cli("run", path).stdout)
        fresh = json.loads(self.cli("run", self.root / "fresh.db").stdout)
        self.assertEqual(recovered, fresh)
        self.assertEqual(recovered["attempts"], 10)
        self.assertEqual(db.execute("SELECT starts FROM attempts WHERE episode=7").fetchone(), (1,))

    def test_invalid_stop(self):
        path = self.root / "invalid.db"
        self.cli("verify", path, "--interrupt-after-commit", "1", code=2)
        self.cli("run", path, "--interrupt-after-commit", "10", code=2)
        self.cli("run", path, "--interrupt-after-commit", "2", "--interrupt-at", "2", code=2)
        self.assertFalse(path.exists())

    def test_invalid_and_duplicate_delivery(self):
        path = self.root / "grades.db"
        self.cli("run", path, "--interrupt-at", "0", code=75)
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        values = list(rollout.ANSWERS[0])
        missing_duplicate = values.copy()
        missing_duplicate.remove(2)
        for invalid in [{"episode": 1, "values": values}, {"episode": 0, "values": missing_duplicate},
                        {"episode": 0, "values": values[::-1]}]:
            with self.assertRaises(ValueError):
                rollout.record(db, 0, invalid)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM grades").fetchone()[0], 0)
        valid = {"episode": 0, "values": values}
        rollout.record(db, 0, valid)
        rollout.record(db, 0, valid)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM grades").fetchone()[0], 1)

    def test_conflicting_replay_preserves_first_grade(self):
        path = self.root / "conflict.db"
        self.cli("run", path)
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        other_order = list(rollout.ANSWERS[1])
        other_order[0], other_order[1] = other_order[1], other_order[0]
        with self.assertRaisesRegex(ValueError, "conflicting result"):
            rollout.record(db, 7, {"episode": 7, "values": other_order})
        self.assertEqual(json.loads(self.cli("verify", path).stdout)["valid_grades"], 10)

    def test_verify_rechecks_stored_output(self):
        path = self.root / "tampered.db"
        self.cli("run", path)
        db = sqlite3.connect(path)
        with db:
            db.execute("UPDATE grades SET reward=1 WHERE episode=7")
        db.close()
        self.assertIn("invalid committed grade", self.cli("verify", path, code=1).stderr)

    def test_dirty_working_directory_is_rejected(self):
        (self.root / "foreign.txt").write_text("marker", encoding="utf-8")
        result = subprocess.run([sys.executable, str(rollout.ACTOR)], cwd=self.root,
                                input=json.dumps(rollout.observation(0)), text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("workspace must be empty", result.stderr)


if __name__ == "__main__":
    unittest.main()
