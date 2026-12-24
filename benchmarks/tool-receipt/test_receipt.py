import sqlite3
import unittest

from run_check import Job, replay, run, setup


class Receipt(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        setup(self.db)
        self.job = Job("north", "week-7", 2, [1300, -100], self.db)

    async def test_exit_zero_is_insufficient(self):
        await replay()

    async def test_wrong_job_never_started(self):
        self.assertFalse(await run(self.job, "week-8"))
        self.assertEqual(self.job.starts, 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM reports").fetchone(), (0,))

    async def test_missing_call_after_success(self):
        self.assertTrue(await run(self.job, self.job.key))
        self.assertFalse(await run(self.job, None))
        self.assertEqual(self.job.starts, 1)

    async def test_identical_job_names(self):
        other = Job("south", "week-7", 2, [500], self.db)
        self.assertTrue(await run(self.job, self.job.key))
        self.assertTrue(await run(other, other.key))
        rows = self.db.execute("SELECT owner,body FROM reports ORDER BY owner").fetchall()
        self.assertEqual(rows, [('north', b'{"revision": 2, "total": 1200}'),
                                ('south', b'{"revision": 2, "total": 500}')])

    async def test_retry_and_conflict(self):
        self.assertTrue(await run(self.job, self.job.key))
        self.assertTrue(await run(self.job, self.job.key))
        self.job.amounts = [99]
        self.assertFalse(await run(self.job, self.job.key))
        self.assertEqual(self.db.execute("SELECT body FROM reports").fetchall(),
                         [(b'{"revision": 2, "total": 1200}',)])
