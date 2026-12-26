from contextlib import closing
from pathlib import Path
import sqlite3
import unittest
from tempfile import TemporaryDirectory

import editor
import revision
import workers


class Sessions(unittest.TestCase):
    def test_delayed_build(self):
        revision.replay()

    def test_reconnect_resend_and_save(self):
        editor.replay()

    def test_listener_closes_independently(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp).resolve() / "total.c"
            source.write_text(editor.SAVED)
            with editor.language_server(source) as client:
                with editor.bridge(client) as port:
                    self.assertEqual(editor.fetch(port)[1], ["saved_total"])
                with self.assertRaises(ConnectionRefusedError):
                    editor.fetch(port)
                self.assertEqual(client.symbols(), ["saved_total"])

    def test_worker_crash(self):
        workers.replay()


class Gate(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "jobs.db"
        self.source = Path(tmp.name) / "total.c"
        self.source.write_text(editor.SAVED)
        workers.setup(self.db)
        self.token = workers.claim(self.db, "A")
        self.rev = workers.revision(self.source)
        self.assertTrue(workers.record(self.db, "A", self.token, self.rev, "saved_total"))

    def test_stale_owner_cannot_release_or_commit(self):
        self.assertEqual(workers.release(self.db, "A", self.token), 1)
        new = workers.claim(self.db, "A")
        self.assertEqual(workers.release(self.db, "A", self.token), 0)
        self.assertFalse(workers.record(self.db, "A", self.token, self.rev, "bad", True))
        self.assertIsNone(workers.claim(self.db, "B"))
        workers.recover(self.db, "A", new, self.source)
        self.assertIsNone(workers.claim(self.db, "A"))

    def test_other_job_cannot_use_token(self):
        self.assertFalse(workers.release(self.db, "B", self.token))
        self.assertFalse(workers.record(self.db, "B", self.token, self.rev, "saved_total", True))

    def test_changed_file(self):
        self.source.write_text(editor.EDIT)
        with self.assertRaisesRegex(RuntimeError, "stale checkpoint"):
            workers.recover(self.db, "A", self.token, self.source)

    def test_wrong_symbol(self):
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("UPDATE checkpoint SET symbol='draft_total'")
        with self.assertRaisesRegex(RuntimeError, "stale checkpoint"):
            workers.recover(self.db, "A", self.token, self.source)


if __name__ == "__main__":
    unittest.main()
