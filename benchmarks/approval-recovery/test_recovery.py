import sqlite3
import unittest

from replay import (EXPECTED, JOB, LEFT, RIGHT, approve, deliver, digest, permission, prepare,
                    reconcile, replay)


class Recovery(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.dest = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.addCleanup(self.dest.close)
        prepare(self.db, 'analyst', JOB, EXPECTED)
        permission(self.db, 'dispatcher', JOB, True)

    def approve(self):
        approve(self.db, 'reviewer', JOB, 1, digest(EXPECTED))

    def send(self, actor='dispatcher', revision=1):
        return deliver(self.db, self.dest, actor, JOB, revision)

    def test_fresh_processes(self):
        replay()

    def test_csv(self):
        self.assertEqual(reconcile(LEFT, RIGHT), EXPECTED)
        self.assertEqual(reconcile(LEFT, 'id,cents\nA,1500\nB,401\nD,-25\n'), EXPECTED)
        self.assertEqual(reconcile(LEFT, LEFT), EXPECTED.splitlines(keepends=True)[0])
        for a, b in [(LEFT+'B,400\n', RIGHT), (LEFT, RIGHT+'B,401\n')]:
            with self.assertRaisesRegex(ValueError, 'duplicate ID B'):
                reconcile(a, b)

    def test_scope(self):
        with self.assertRaises(PermissionError):
            approve(self.db, 'analyst', JOB, 1, digest(EXPECTED))
        with self.assertRaises(ValueError):
            self.send()
        self.approve()
        for actor in ('analyst', 'reviewer', 'other', 'unknown'):
            with self.assertRaises(PermissionError):
                self.send(actor)
        self.assertEqual(self.dest.total_changes, 0)
        self.assertEqual(self.send(), 'delivered')

    def test_stale_review(self):
        self.approve()
        prepare(self.db, 'analyst', JOB, EXPECTED)
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.approve()
        for version in (1, 2):
            with self.assertRaisesRegex(ValueError, 'approval'):
                self.send(revision=version)
        self.assertEqual(self.dest.total_changes, 0)

    def test_changed_payload(self):
        self.approve()
        with self.db:
            self.db.execute("UPDATE reports SET payload='changed'")
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.send()
        self.assertEqual(self.dest.total_changes, 0)

    def test_conflicting_receipt(self):
        self.approve()
        with self.assertRaises(SystemExit):
            deliver(self.db, self.dest, 'dispatcher', JOB, 1, True)
        with self.dest:
            self.dest.execute("UPDATE receipts SET payload='different'")
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            self.send()
        self.assertEqual(self.db.execute('SELECT done FROM reports').fetchone(), (0,))
