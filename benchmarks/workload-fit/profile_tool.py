# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Replay a trusted order check with a local process and simulated Floo transport."""
from contextlib import closing
from decimal import Decimal
from hashlib import sha256
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from floo_sandbox import App, Sandbox, carrier


# The child and launcher are trusted, fixed sources. Only the input file varies.
PROFILE = r"""
import json, os, sys, tempfile, time
child = '''
import json, time
with open("order.json") as f:
    amounts = json.load(f)
scratch = bytearray(24 * 1024**2)
time.sleep(3)
print(sum(amounts))
'''
with tempfile.TemporaryFile() as out:
    start = time.monotonic()
    pid = os.posix_spawn(sys.executable, [sys.executable, "-IB", "-c", child], {},
                         file_actions=[(os.POSIX_SPAWN_DUP2, out.fileno(), 1)])
    _, status, usage = os.wait4(pid, 0)
    wall = time.monotonic() - start
    out.seek(0)
    code = os.waitstatus_to_exitcode(status)
    if code != 0:
        raise SystemExit("child failed: %d" % code)
    peak = usage.ru_maxrss
    if sys.platform == "darwin":
        peak = (peak + 1023) // 1024
    print(json.dumps(dict(result=int(out.read()), user_s=usage.ru_utime,
                          system_s=usage.ru_stime, peak_kib=peak, wall_s=wall)))
"""


def measure(app, data):
    box = Sandbox.create(app=app, cpu=1, memory=512, timeout=120, block_network=True)
    try:
        box.filesystem.write_text(data, "/work/order.json")
        command = box.exec("python3", "-IB", "-c", PROFILE, workdir="/work", timeout=15)
        if command.wait() != 0:
            raise RuntimeError("command failed")
        sample = json.loads(command.stdout.read())
        if sample["result"] != sum(json.loads(data)):
            raise ValueError("wrong result")
        if not all(math.isfinite(sample[k]) and sample[k] >= 0
                   for k in ("user_s", "system_s", "peak_kib", "wall_s")):
            raise ValueError("bad measurement")
        sample["cpu_s"] = sample["user_s"] + sample["system_s"]
        return sample
    finally:
        box.terminate(wait=True)


def order(path, app, owner, job, amounts):
    # App-side record. One authorized owner and one immutable input per job.
    data = json.dumps(amounts)
    revision = sha256(data.encode()).hexdigest()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, owner TEXT, rev TEXT, report TEXT)")
        claimed = db.execute("INSERT OR IGNORE INTO jobs VALUES (?,?,?,NULL)", (job, owner, revision))
        if not claimed.rowcount:
            who, rev, report = db.execute("SELECT owner, rev, report FROM jobs WHERE id=?", (job,)).fetchone()
            if who != owner:
                raise PermissionError("wrong owner")
            if rev != revision:
                raise ValueError("input changed")
            if report is None:
                raise RuntimeError("reconcile before retry")
            return json.loads(report)
    # Commit the claim before dispatch. A lost reply leaves the job unresolved.
    sample = measure(app, data)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE jobs SET report=? WHERE id=?", (json.dumps(sample), job))
    return sample


class Tool(unittest.TestCase):
    def setUp(self):
        self.assertEqual(version("floo-sandbox"), "0.7.0")
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.db = self.root / "app.db"
        self.events = []
        self.fault = None
        self.enterContext(patch.dict(os.environ, {"FLOO_API_KEY": "fixture", "FLOO_ORG_ID": "test",
                                                  "FLOO_API_URL": "http://127.0.0.1:1"}, clear=True))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline")))
        self.enterContext(patch.object(carrier, "_asked", self.respond))
        self.app = App.lookup("demo")

    def respond(self, kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        if op in {"session", "direct"}:
            return {}, b""
        fields, data = carrier.unpacked(body)
        if op == "app":
            return {"app_id": "local"}, b""
        self.events.append(op)
        if op == "create":
            self.assertEqual(fields["network"], {"blocked": True})
            self.assertEqual(fields["cpu"], [1, 1])
            self.assertEqual(fields["memory"], [512, 512])
            self.assertEqual(fields["timeout"], 120)
            self.assertFalse(fields.get("env"))
            self.guest = TemporaryDirectory(dir=self.root)
            self.addCleanup(self.guest.cleanup)
            return {"sandbox_id": "tool"}, b""
        self.assertEqual(fields["sandbox_id"], "tool")
        if op == "write":
            self.assertEqual(fields["path"], "/work/order.json")
            (Path(self.guest.name) / "order.json").write_bytes(data)
            return {}, b""
        if op == "run":
            self.assertEqual((fields["workdir"], fields["timeout"]), ("/work", 15))
            self.assertEqual(fields["args"], ["python3", "-IB", "-c", PROFILE])
            code = 0
            if self.fault == "exit":
                code, result = 7, b""
            elif self.fault == "output":
                result = b'{"result":0}'
            else:
                proc = subprocess.run([sys.executable, "-IB", "-c", PROFILE], cwd=self.guest.name,
                                      env={}, timeout=15, capture_output=True, check=True)
                result = proc.stdout
            return dict(process_id="job", chunks=[[1, len(result)]] if result else [],
                        ended=True, timed_out=False, returncode=code), result
        self.assertEqual(op, "terminate")
        self.guest.cleanup()
        return {"exit_code": 0}, b""

    def check_job(self, owner="A", amounts=(13, 29)):
        return order(self.db, self.app, owner, "job-1", amounts)

    def test_reopen(self):
        sample = self.check_job()
        self.assertEqual(sample["result"], 42)
        self.assertGreaterEqual(sample["wall_s"], 3)
        self.assertGreater(sample["peak_kib"], 0)
        self.assertEqual(sample["cpu_s"], sample["user_s"] + sample["system_s"])
        self.assertFalse(Path(self.guest.name).exists())
        self.assertEqual(self.check_job(), sample)
        with self.assertRaises(PermissionError):
            self.check_job(owner="B")
        with self.assertRaisesRegex(ValueError, "input changed"):
            self.check_job(amounts=(14, 28))
        self.assertEqual(self.events, ["create", "write", "run", "terminate"])
        print(sys.platform, json.dumps(sample), "reopened without a second command")

    def check_failure(self, fault, error):
        self.fault = fault
        with self.assertRaises(error):
            self.check_job()
        with self.assertRaisesRegex(RuntimeError, "reconcile"):
            self.check_job()
        self.assertEqual(self.events, ["create", "write", "run", "terminate"])

    def test_idle_model(self):
        # Published rates per hour on a small VM. Only the gap, no storage or app costs.
        held = Decimal("0.25") * Decimal("0.045") + Decimal("0.5") * Decimal("0.015")
        def batch(seconds):
            return (1000 * held * seconds / 3600).quantize(Decimal("0.000001"))
        self.assertEqual([batch(t) for t in (1800, 5, 0)],
                         [Decimal("9.375000"), Decimal("0.026042"), Decimal("0.000000")])
        print("modeled idle compute credits for 1000 gaps:", batch(1800), batch(5), batch(0))

    def test_bad_output(self):
        self.check_failure("output", ValueError)

    def test_failed_command(self):
        self.check_failure("exit", RuntimeError)


if __name__ == "__main__":
    unittest.main(verbosity=2)
