import io
import sqlite3
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from floo_sandbox import Sandbox, exception
from sdk_batch import Local, collect, ledger, pending, replay, run_wave


class Dispatch(unittest.TestCase):
    def test_replay(self):
        messages = io.StringIO()
        with redirect_stdout(messages):
            replay()
        self.assertIn("10/10 accepted; total: 355", messages.getvalue())

    def test_wait_and_cancel_allocate_nothing(self):
        transport = Local()
        with ledger(":memory:") as db, transport.app() as app:
            for decision in (False, None, "pending", "canceled"):
                run_wave(db, app, ready=decision)
            self.assertEqual(len(pending(db)), 10)
            self.assertEqual(transport.count, 0)

    def test_serial_queue(self):
        transport = Local()
        with ledger(":memory:") as db, transport.app() as app:
            run_wave(db, app, ready=True, width=1)
            self.assertEqual(pending(db), [])
            self.assertEqual(transport.peak, 1)
            self.assertEqual(transport.boxes, {})

    def test_reject_accidental_default_network(self):
        transport = Local()
        with transport.app() as app:
            with self.assertRaisesRegex(ValueError, "blocked egress"):
                Sandbox.create(app=app, cpu=1, memory=512, timeout=120)
        self.assertEqual(transport.count, 0)

    def test_reject_unexpected_environment(self):
        transport = Local()
        with transport.app() as app:
            with self.assertRaisesRegex(ValueError, "unexpected allocation"):
                Sandbox.create(
                    app=app,
                    cpu=1,
                    memory=512,
                    timeout=120,
                    block_network=True,
                    env={"EXAMPLE": "fixture"},
                )
        self.assertEqual(transport.count, 0)

    def test_wrong_or_duplicate_output(self):
        with ledger(":memory:") as db:
            for code, output in [(1, "7 37\n"), (0, "8 38\n"), (0, "7 37\nextra")]:
                with self.assertRaises(ValueError):
                    collect(db, 7, code, output)
            self.assertIn(7, pending(db))
            collect(db, 7, 0, "7 37\n")
            with self.assertRaises(sqlite3.IntegrityError):
                collect(db, 7, 0, "7 37\n")
            self.assertNotIn(7, pending(db))

    def test_cleanup_after_command_failure(self):
        transport = Local()
        with ledger(":memory:") as db, transport.app() as app:
            with patch(
                "sdk_batch.subprocess.check_output",
                side_effect=[b"1 31\n", OSError("stopped")],
            ):
                with self.assertRaisesRegex(exception.ConnectionError, "stopped"):
                    run_wave(db, app, ready=True)
            self.assertEqual(transport.count, 2)
            self.assertEqual(transport.boxes, {})
            self.assertEqual(len(pending(db)), 10)


if __name__ == "__main__":
    unittest.main()
