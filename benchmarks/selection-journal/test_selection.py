from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from select_patch import decide, init, replay, state, submit


class Selection(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'state.db'
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        init(self.db)

    def test_restart(self):
        replay()

    def test_reject_regression_and_tie(self):
        for name, result in [('memorized', 'rejected'), ('fix', 'accepted'), ('equivalent', 'rejected')]:
            submit(self.db, name, name)
            self.assertEqual(decide(self.db, name), result)
        self.assertEqual(state(self.path)[0], (1, 'fix'))

    def test_grader_changed(self):
        submit(self.db, 'A', 'fix')
        with self.db:
            self.db.execute("UPDATE current SET grader='shipping-v2'")
        self.assertEqual(decide(self.db, 'A'), 'grader changed')
        self.assertEqual(state(self.path)[0], (0, 'base'))

    def test_racing_candidates(self):
        submit(self.db, 'A', 'fix')
        submit(self.db, 'B', 'equivalent')
        gate = Barrier(2)
        def finish(trial):
            with closing(sqlite3.connect(self.path)) as db:
                gate.wait(timeout=10)
                return decide(db, trial)
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(finish, ['A', 'B'])), ['accepted', 'stale'])
        self.assertEqual(state(self.path)[0][0], 1)

    def test_duplicate_submission(self):
        submit(self.db, 'A', 'fix')
        with self.assertRaises(sqlite3.IntegrityError):
            submit(self.db, 'A', 'memorized')
        self.assertEqual(decide(self.db, 'A'), 'accepted')
        self.assertEqual(decide(self.db, 'A'), 'accepted')
        self.assertEqual(state(self.path)[0], (1, 'fix'))
