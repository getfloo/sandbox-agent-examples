# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""One immutable CPU grading job. All authority and service replies are synthetic."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from floo_sandbox import App, Sandbox, exception, wire


@contextmanager
def transaction(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        yield db


def reserve(path, parent):
    # One database for one owner, input revision, policy and episode.
    with transaction(path) as db:
        row = db.execute("SELECT seq,parent,closed,reward FROM attempts ORDER BY seq DESC LIMIT 1").fetchone()
        if row:
            seq, old, closed, reward = row
            if not closed or reward is not None or parent == old or seq >= 2:
                return None
        return db.execute("INSERT INTO attempts(parent) VALUES (?)", (parent,)).lastrowid


def dispatch(path, parent, client):
    seq = reserve(path, parent)
    if seq is None:
        return "held"
    # Never redeliver a reserved create, even on restart before a reply is recorded.
    try:
        app = App.lookup("fixture", client=client)
        child = Sandbox.create(app=app, client=client, timeout=600)
    except (exception.ConnectionError, exception.NotFoundError):
        return "unknown"
    with transaction(path) as db:
        bound = db.execute("""
            UPDATE attempts SET child=? WHERE parent=? AND seq=? AND closed=0
            AND child IS NULL AND reward IS NULL
        """, (child.object_id, parent, seq)).rowcount
    return "bound" if bound else "reconcile"


def receipt(path, seq, parent, child, *, retired=False, reward=None):
    # Only a trusted coordinator supplies these facts. No such receipt API is assumed.
    # retired attests final closure AND resolution of outstanding grade writes.
    if not child or type(retired) is not bool:
        raise ValueError("invalid evidence")
    if reward is not None and (type(reward) is not int or reward not in (0, 1)):
        raise ValueError("invalid grade")
    with transaction(path) as db:
        return db.execute("""
            UPDATE attempts SET child=?, closed=?, reward=coalesce(reward,?)
            WHERE seq=? AND parent=? AND closed=0 AND (child IS NULL OR child=?)
            AND (reward IS NULL OR ? IS NULL OR reward=?)
        """, (child, retired, reward, seq, parent, child, reward, reward)).rowcount == 1


class Recovery(unittest.TestCase):
    def setUp(self):
        self.assertEqual(version("floo-sandbox"), "0.7.0")
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.path = Path(self.enterContext(TemporaryDirectory())) / "job.db"
        with transaction(self.path) as db:
            db.execute("""CREATE TABLE attempts(
                seq INTEGER PRIMARY KEY, parent TEXT UNIQUE, child TEXT UNIQUE,
                closed INTEGER DEFAULT 0, reward INTEGER)""")
        self.creates = []
        self.failure = "lost"

    def send(self, op, fields, data):
        if op == "app":
            return {"app_id": "fixture"}, b""
        if op == "session":
            return {}, b""
        self.assertEqual(op, "create")
        self.assertNotIn("name", fields)
        self.assertEqual(fields["timeout"], 600)
        self.creates.append("child-" + str(len(self.creates) + 1))
        if self.failure == "lost":
            raise exception.ConnectionError("reply lost")
        if self.failure == "parent ended":
            raise exception.NotFoundError("worker ended during creation")
        return {"sandbox_id": self.creates[-1]}, b""

    def restart(self, parent):
        return dispatch(self.path, parent, wire.Remote(self.send))

    def test_worker_disappears(self):
        self.failure = "parent ended"
        self.assertEqual(self.restart("a"), "unknown")
        self.assertEqual(self.restart("b"), "held")
        self.assertEqual(self.creates, ["child-1"])

    def test_after_reservation_before_send(self):
        self.assertEqual(reserve(self.path, "a"), 1)
        self.assertEqual(self.restart("b"), "held")
        self.assertEqual(self.creates, [])

    def test_zero_is_durable_even_after_cleanup(self):
        self.assertEqual(self.restart("a"), "unknown")
        self.assertTrue(receipt(self.path, 1, "a", "child-1", reward=0))
        self.assertFalse(receipt(self.path, 1, "a", "child-1", reward=1))
        self.assertTrue(receipt(self.path, 1, "a", "child-1", retired=True))
        self.assertEqual(self.restart("b"), "held")
        with transaction(self.path) as db:
            self.assertEqual(db.execute("SELECT count(reward), sum(reward) FROM attempts").fetchone(), (1, 0))
        self.assertEqual(len(self.creates), 1)

    def test_confirmed_retirement_allows_one_replacement(self):
        self.assertEqual(self.restart("a"), "unknown")
        self.assertFalse(receipt(self.path, 1, "b", "child-1", retired=True))
        self.assertTrue(receipt(self.path, 1, "a", "child-1"))
        self.assertFalse(receipt(self.path, 1, "a", "other", retired=True))
        self.assertEqual(self.restart("b"), "held")
        self.assertTrue(receipt(self.path, 1, "a", "child-1", retired=True))
        self.failure = None
        barrier = Barrier(2)

        def race(parent):
            barrier.wait(timeout=5)
            return self.restart(parent)

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(race, ["b", "c"])), ["bound", "held"])
        self.assertFalse(receipt(self.path, 1, "a", "child-1", reward=1))
        self.assertEqual(self.creates, ["child-1", "child-2"])

    def test_late_create_reply_does_not_reopen_retired_job(self):
        self.failure = None

        def delayed(op, fields, data):
            reply = self.send(op, fields, data)
            if op == "create":
                # The app learned the final disposition by another trusted channel.
                self.assertTrue(receipt(self.path, 1, "a", "child-1", retired=True))
                self.assertEqual(self.restart("b"), "bound")
            return reply

        self.assertEqual(dispatch(self.path, "a", wire.Remote(delayed)), "reconcile")
        with transaction(self.path) as db:
            rows = db.execute("SELECT parent,child,closed FROM attempts ORDER BY seq").fetchall()
        self.assertEqual(rows, [("a", "child-1", 1), ("b", "child-2", 0)])
        self.assertEqual(self.creates, ["child-1", "child-2"])

    def test_named_request_is_only_client_evidence(self):
        seen = []

        def capture(op, fields, data):
            if op == "create":
                seen.append(fields["name"])
                return {"sandbox_id": "simulated"}, b""
            return self.send(op, fields, data)

        client = wire.Remote(capture)
        app = App.lookup("fixture", client=client)
        Sandbox.create(app=app, client=client, timeout=600, name="trial-7")
        self.assertEqual(seen, ["trial-7"])


if __name__ == "__main__":
    unittest.main()
