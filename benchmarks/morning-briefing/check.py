import hashlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from briefing import SCHEMA, checkpoint

SLOT = datetime.fromisoformat("2026-12-22T22:00:00+00:00")
LATE = "2026-12-23T16:05:00+00:00"  # December 24, 01:05 in Tokyo
NOTES = b"Pack the telescope\nMeet at the pier."
SHA = hashlib.sha256(NOTES).hexdigest()


class Briefing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "notes.db"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        with self.db:
            self.db.executemany("INSERT INTO notes VALUES (?, ?, ?, ?)", [
                ("reader-7", "2026-12-22", 3, NOTES),
                ("reader-8", "2026-12-22", 3, b"Other reader"),
                ("reader-7", "2026-12-23", 3, b"Wrong day"),
            ])
            self.key = checkpoint(self.db, "reader-7", SLOT, "Asia/Tokyo", 3, SHA)
        self.assertEqual(self.key, ("reader-7", "2026-12-23"))

    def command(self, now=LATE, key=None):
        return [sys.executable, "-B", Path(__file__).with_name("briefing.py"),
                self.path, *(key or self.key), now]

    def attempt(self, *args, **kwargs):
        return subprocess.check_output(self.command(*args, **kwargs), text=True, timeout=15).strip()

    def reports(self):
        return self.db.execute("SELECT * FROM reports").fetchall()

    def test_late_retry_uses_checkpoint(self):
        # The approved copy is unavailable at 07:00. Two revisions arrive later.
        with self.db:
            self.db.execute("DELETE FROM notes WHERE reader='reader-7' AND day='2026-12-22'")
        self.assertEqual(self.attempt(SLOT.isoformat()), "check notes")
        with self.db:
            self.db.execute("INSERT INTO notes VALUES ('reader-7','2026-12-22',3,?)", (NOTES,))
            self.db.execute("INSERT INTO notes VALUES ('reader-7','2026-12-22',4,?)", (b"Newer edit",))
        self.assertEqual(self.attempt(), "saved")
        self.assertEqual(self.attempt(), "already saved")
        self.assertEqual(self.reports(), [(*self.key, 3, SHA, "2026-12-23 from 2026-12-22: Pack the telescope")])
        print(self.reports()[0][-1], "| revision 3 | one report")

    def test_lost_receipt(self):
        subprocess.run(self.command(SLOT.isoformat()), stdout=subprocess.DEVNULL, check=True, timeout=15)
        with self.db:
            self.db.execute("DELETE FROM notes")
        self.assertEqual(self.attempt(), "already saved")
        self.assertEqual(len(self.reports()), 1)

    def test_missing_or_changed(self):
        where = "WHERE reader='reader-7' AND day='2026-12-22'"
        with self.db:
            self.db.execute("UPDATE notes SET body=? " + where, (b"Changed bytes",))
        self.assertEqual(self.attempt(), "check notes")
        with self.db:
            self.db.execute("DELETE FROM notes " + where)
        self.assertEqual(self.attempt(), "check notes")
        self.assertEqual(self.reports(), [])

    def test_unusable_approved_notes_leave_slot_open(self):
        for body in (b"", b"\n", b"   \n\t", b"\xff"):
            with self.subTest(body=body):
                with self.db:
                    self.db.execute("UPDATE notes SET body=? WHERE reader='reader-7' AND day='2026-12-22'",
                                    (body,))
                    self.db.execute("UPDATE due SET digest=?", (hashlib.sha256(body).hexdigest(),))
                self.assertEqual(self.attempt(), "check notes")
                self.assertEqual(self.reports(), [])

    def test_wrong_slot_or_early(self):
        self.assertEqual(self.attempt("2026-12-22T21:59:59+00:00"), "too early")
        self.assertEqual(self.attempt(key=("reader-8", self.key[1])), "unknown slot")
        self.assertEqual(self.attempt(key=("reader-7", "2026-12-24")), "unknown slot")
        self.assertEqual(self.reports(), [])

    def test_two_processes(self):
        with subprocess.Popen(self.command(), stdout=subprocess.PIPE, text=True) as first:
            second = self.attempt()
            result = first.communicate(timeout=15)[0].strip()
            self.assertEqual(first.returncode, 0)
        self.assertCountEqual([result, second], ["saved", "already saved"])
        self.assertEqual(len(self.reports()), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
