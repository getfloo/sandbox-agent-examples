from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import patch

import parallel_regrade as run


class ParallelGrades(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        run.setup(self.root)

    def test_resume_without_actor(self):
        with patch("regrade.execute", side_effect=AssertionError("regenerated")):
            run.replay(self.root)
        with run.write(self.root) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM scores").fetchone(), (20,))
            self.assertEqual(db.execute("SELECT reward FROM scores WHERE episode=7 ORDER BY grader")
                             .fetchall(), [(1,), (0,)])

    def test_cleanup_wins_admission(self):
        self.assertTrue(run.cleanup(self.root))
        with self.assertRaisesRegex(ValueError, "unavailable"):
            run.start(self.root)
        self.assertEqual(run.visible(self.root), (run.OLD, 10, 10))
        self.assertEqual(len(list((self.root / "archive").glob("*.json"))), 10)

    def test_start_contends_with_cleanup(self):
        barrier = Barrier(2, timeout=5)

        def admit():
            barrier.wait()
            try:
                run.start(self.root)
            except ValueError as error:
                self.assertEqual(str(error), "batch unavailable")
                return False
            return True

        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(admit)
            barrier.wait()
            retired = run.cleanup(self.root)
            self.assertNotEqual(retired, future.result())
        self.assertEqual((self.root / "cache/7.json").exists(), not retired)

    def test_incomplete_and_retry(self):
        run.start(self.root)
        for i in range(9):
            run.stage(self.root, i)
        path = self.root / "cache/9.json"
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed output"):
            run.stage(self.root, 9)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            run.publish(self.root)
        self.assertFalse(run.cleanup(self.root))
        self.assertEqual(run.visible(self.root), (run.OLD, 10, 10))
        run.start(self.root)
        self.assertEqual(run.missing(self.root), [9])
        path.write_bytes((self.root / "archive/9.json").read_bytes())
        run.stage(self.root, 9)
        self.assertTrue(run.publish(self.root))
        self.assertTrue(run.cleanup(self.root))

    def test_late_duplicate_keeps_its_read_pin(self):
        run.start(self.root)
        ready, release = Event(), Event()

        def pause():
            ready.set()
            if not release.wait(10):
                raise TimeoutError("stalled duplicate")

        with ThreadPoolExecutor(1) as pool:
            duplicate = pool.submit(run.stage, self.root, 7, pause)
            try:
                self.assertTrue(ready.wait(5))
                for episode in run.EPISODES:
                    run.stage(self.root, episode)
                self.assertTrue(run.publish(self.root))
                self.assertFalse(run.cleanup(self.root))
                self.assertEqual(run.visible(self.root), (run.NEW, 10, 9))
            finally:
                release.set()
            self.assertFalse(duplicate.result())
        self.assertTrue(run.cleanup(self.root))
        self.assertTrue(run.cleanup(self.root))

    def test_definition_change(self):
        run.start(self.root)
        with run.write(self.root) as db:
            db.execute("UPDATE source SET seed=seed+1 WHERE episode=8")
        with self.assertRaisesRegex(ValueError, "different input batch"):
            run.stage(self.root, 0)
        with self.assertRaisesRegex(ValueError, "different input batch"):
            run.publish(self.root)

    def test_conflict(self):
        run.start(self.root)
        run.stage(self.root, 7)
        with patch("parallel_regrade.score", return_value=1):
            with self.assertRaisesRegex(ValueError, "conflicting score"):
                run.stage(self.root, 7)
        self.assertEqual(run.visible(self.root), (run.OLD, 10, 10))

    def test_retention_can_change_the_choice(self):
        small, rerun = run.cost(1)
        large, other = run.cost(16)
        self.assertEqual(rerun, other)
        self.assertLess(small, rerun)
        self.assertGreater(large, rerun)


if __name__ == "__main__":
    unittest.main()
