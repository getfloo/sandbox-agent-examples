# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""One turn each in 100 synthetic chats. Real local files, no model or hosted calls."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from decimal import Decimal
from importlib.metadata import version
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from floo_sandbox import App, Sandbox, wire

# A fixed trusted tool. The caller supplies data, never the executable or a path.
TOOL = """
from pathlib import Path
import json
job = json.loads(Path('stock.json').read_text())
out = {'job': job['job'], 'empty': sorted(k for k, v in job['items'].items() if v == 0)}
Path('report.json').write_text(json.dumps(out))
"""


class Inbox:
    def __init__(self, path, client):
        self.path, self.client = path, client
        self.app = App.lookup("chat", client=client)

    def dispatch(self, owner, chat, turn, stock):
        # The caller authenticates the owner and authorizes the chat. Model choices are scripted.
        if stock is None:
            return "text"
        payload = json.dumps(stock, sort_keys=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            claim = db.execute("INSERT OR IGNORE INTO jobs(owner,chat,turn,payload) VALUES (?,?,?,?)",
                               (owner, chat, turn, payload))
            if not claim.rowcount:
                original, = db.execute("SELECT payload FROM jobs WHERE owner=? AND chat=? AND turn=?",
                                       (owner, chat, turn)).fetchone()
                if original != payload:
                    raise ValueError("turn changed")
                return "already claimed"
            job = claim.lastrowid
        # Only the caller that committed the claim may dispatch.
        box = Sandbox.create(app=self.app, client=self.client, cpu=1, memory=512,
                             timeout=300, block_network=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE jobs SET machine=? WHERE id=?", (box.object_id, job))
        box.filesystem.write_text(json.dumps(dict(job=job, items=stock)), "/work/stock.json")
        command = box.exec("python3", "-IB", "-c", TOOL, workdir="/work", timeout=10)
        if command.wait() != 0:
            raise RuntimeError("tool failed")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE jobs SET finished=1 WHERE id=?", (job,))
        return "finished"

    def collect(self, owner, job):
        # A single collector. Only read a report after recording a successful exit.
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT machine, finished, payload, saved FROM jobs WHERE id=? AND owner=?",
                             (job, owner)).fetchone()
            if row is None:
                raise PermissionError("unavailable")
            machine, finished, payload, saved = row
            if saved is not None:
                return json.loads(saved)
            if not finished:
                raise RuntimeError("reconcile the command first")
            box = Sandbox.from_id(machine, client=self.client)
            report = json.loads(box.filesystem.read_bytes("/work/report.json"))
            expected = sorted(item for item, count in json.loads(payload).items() if count == 0)
            if report != {"job": job, "empty": expected}:
                raise ValueError("wrong report")
            with db:
                db.execute("UPDATE jobs SET saved=? WHERE id=?", (json.dumps(report), job))
            box.terminate(wait=True)
            return report


class Chats(unittest.TestCase):
    def setUp(self):
        self.assertEqual(version("floo-sandbox"), "0.7.0")
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "app.db"
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE jobs(id INTEGER PRIMARY KEY, owner TEXT, chat TEXT, turn TEXT,
                       payload TEXT, machine TEXT, finished INTEGER DEFAULT 0, saved TEXT,
                       UNIQUE(owner, chat, turn))""")
        self.calls = Counter()
        self.client = wire.Remote(self.send)
        self.inbox = Inbox(self.path, self.client)

    def send(self, op, fields, data):
        self.calls[op] += 1
        if op == "app":
            return {"app_id": "demo"}, b""
        if op == "create":
            self.assertEqual(fields["network"], {"blocked": True})
            self.assertEqual(fields["cpu"], [1, 1])
            self.assertEqual(fields["memory"], [512, 512])
            self.assertFalse(fields.get("env"))
            self.assertEqual(fields["timeout"], 300)
            tag = f"local-{self.calls[op]}"
            (self.root / tag).mkdir()
            return {"sandbox_id": tag}, b""
        folder = self.root / fields["sandbox_id"]
        if op == "session":
            return {}, b""
        if op == "write":
            self.assertEqual(fields["path"], "/work/stock.json")
            (folder / "stock.json").write_bytes(data)
            return {}, b""
        if op == "run":
            self.assertEqual(fields["args"], ["python3", "-IB", "-c", TOOL])
            self.assertEqual(fields["workdir"], "/work")
            subprocess.run([sys.executable, "-IB", "-c", TOOL], cwd=folder, env={},
                           check=True, timeout=10)
            return dict(process_id="stock", ended=True, chunks=[], timed_out=False, returncode=0), b""
        if op == "read":
            self.assertEqual(fields["path"], "/work/report.json")
            raw = (folder / "report.json").read_bytes()
            return {"whole": len(raw)}, raw
        self.assertEqual(op, "terminate")
        shutil.rmtree(folder)
        return {"exit_code": 0}, b""

    def test_mix(self):
        for i in range(90):
            self.assertEqual(self.inbox.dispatch(f"owner-{i}", "chat", "turn-1", None), "text")
        self.assertEqual(self.calls["create"], 0)
        for i in range(90, 100):
            self.inbox.dispatch(f"owner-{i}", "chat", "turn-1", {f"sku-{i}": 0, "other": 2})
        # Reopen from the app database after dropping every dispatch handle.
        self.assertEqual(self.calls["read"], 0)
        replacement = Inbox(self.path, self.client)
        with self.assertRaises(PermissionError):
            replacement.collect("owner-91", 1)
        self.assertEqual(self.calls["read"], 0)
        for job in range(1, 11):
            owner = f"owner-{89+job}"
            expected = {"job": job, "empty": [f"sku-{89+job}"]}
            self.assertEqual(replacement.collect(owner, job), expected)
            self.assertEqual(replacement.collect(owner, job), expected)
        self.assertEqual([self.calls[k] for k in ("create", "run", "read", "terminate")], [10]*4)
        self.assertFalse(list(self.root.glob("local-*")))
        print("100 chats, 90 text answers, 10 tools, 10 reports, 10 reopens, 10 terminations")

    def test_two_tabs(self):
        gate = Barrier(2)
        def tab():
            gate.wait(timeout=5)
            return self.inbox.dispatch("sam", "first", "turn-1", {"A": 0})
        with ThreadPoolExecutor(2) as pool:
            replies = [pool.submit(tab) for _ in range(2)]
            self.assertCountEqual([r.result() for r in replies], ["already claimed", "finished"])
        with self.assertRaisesRegex(ValueError, "turn changed"):
            self.inbox.dispatch("sam", "first", "turn-1", {"B": 0})
        self.assertEqual(self.inbox.collect("sam", 1)["empty"], ["A"])
        self.assertEqual(self.calls["run"], 1)

    def test_same_owner_different_chats(self):
        for index, chat in enumerate(("first", "second"), start=1):
            self.inbox.dispatch("sam", chat, "turn-1", {chat: 0})
            self.assertEqual(self.inbox.collect("sam", index)["empty"], [chat])
        self.assertEqual(self.calls["run"], 2)

    def test_unconfirmed_and_wrong_job(self):
        self.inbox.dispatch("a", "first", "turn-1", {"A": 0})
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE jobs SET finished=0")
        with self.assertRaises(RuntimeError):
            self.inbox.collect("a", 1)
        self.assertEqual(self.calls["read"], 0)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE jobs SET finished=1")
        (self.root / "local-1/report.json").write_text('{"job":2,"empty":["A"]}')
        with self.assertRaises(ValueError):
            self.inbox.collect("a", 1)
        self.assertEqual(self.calls["run"], 1)
        self.assertEqual(self.calls["terminate"], 0)

    def test_capacity_and_cost_model(self):
        # Capacity is a simultaneous peak. Local dispatch above is serial.
        free = 16
        tools = 10
        self.assertLessEqual(tools, free)
        self.assertGreater(tools * 2, free)  # one attached worker per test plus its VM
        self.assertEqual(min(tools, free // 2), 8)
        # Repeat the mix 100 times. Only the 1,000 tool turns get test VMs.
        memory = Decimal("0.5") * Decimal("0.015")
        cpu = Decimal("0.045")
        active, warm = cpu + memory, cpu / 4 + memory
        vm = 1000 * (3 * active + 5 * warm) / 3600
        standby = 1000 * 60 * memory / 3600
        self.assertEqual(round(vm, 6), Decimal("0.069792"))
        self.assertEqual(standby, Decimal("0.125"))
        print("modeled credits for 1000 tools: VM", round(vm, 6), "optional standby", standby)


if __name__ == "__main__":
    unittest.main(verbosity=2)
