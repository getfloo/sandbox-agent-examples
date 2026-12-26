"""An application queue, and a separate deterministic two-process fault test."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
import json
import os
from multiprocessing import get_context
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import time
import unittest


def responses(channel):
    with channel:
        channel.settimeout(6)
        for i in range(1, 6):
            if channel.recv(32) != str(i).encode():
                raise ValueError("out of order")
            if i in {2, 4}:
                continue
            time.sleep(0.3)
            channel.send(str(i).encode())
        if channel.recv(32) != b"done":
            raise ValueError("unexpected closing marker")


class Queue:
    """One dispatcher checks available capacity before handing out a job."""

    def __init__(self, limit):
        self.nightly = deque(range(500))
        self.fixes = deque()
        self.limit = limit
        self.streak = 0

    def take(self, *, free=1, reserved=0, fix_size=1):
        # One-vCPU nightly jobs. The caller accounts for pending and active attempts.
        if free < 0 or reserved < 0 or fix_size < 1:
            raise ValueError("invalid capacity")
        nightly_allowed = self.nightly and free > reserved
        if self.fixes and (not nightly_allowed or self.limit is None or self.streak < self.limit):
            if free < fix_size:
                return None  # Allow capacity to accumulate for the head of the queue.
            self.streak += 1
            return self.fixes.popleft()
        if nightly_allowed:
            self.streak = 0
            return self.nightly.popleft()
        return None


def nightly_task(channel):
    with channel:
        channel.send(("ready", os.getpid()))
        if not channel.poll(20) or channel.recv() != "finish":
            raise RuntimeError("nightly controller missing")
        channel.send(("done", os.getpid()))


@contextmanager
def running_task():
    ctx = get_context("spawn")
    controller, child = ctx.Pipe()
    task = ctx.Process(target=nightly_task, args=(child,))
    with controller, child:
        task.start()
        try:
            if not controller.poll(10) or controller.recv() != ("ready", task.pid):
                raise RuntimeError("nightly failed to start")
            yield task
            controller.send("finish")
            if not controller.poll(5) or controller.recv() != ("done", task.pid):
                raise RuntimeError("nightly was interrupted")
            task.join(5)
            if task.exitcode != 0:
                raise RuntimeError("nightly failed")
        finally:
            if task.is_alive():
                task.terminate()
                task.join(3)
            task.close()


def reserve(path, slot, completed, gate=None):
    # Synthetic controller. A slot holds a unique attempt ID until confirmed completion.
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        if gate:
            gate.wait(timeout=5)
        db.execute("BEGIN IMMEDIATE")
        owner = db.execute("SELECT attempt FROM slots WHERE id=?", (slot,)).fetchone()
        if completed is None or owner != (completed,):
            return None
        fixes, nightly, streak = db.execute("SELECT * FROM pending").fetchone()
        queue = Queue(3)
        queue.fixes = deque(json.loads(fixes))
        queue.nightly = deque(json.loads(nightly))
        queue.streak = streak
        next_job = queue.take()
        db.execute("UPDATE slots SET attempt=? WHERE id=?", (next_job, slot))
        db.execute("UPDATE pending SET fixes=?, nightly=?, streak=?",
                   (json.dumps(list(queue.fixes)), json.dumps(list(queue.nightly)), queue.streak))
        return next_job


def first_dispatcher(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE slots (id INTEGER PRIMARY KEY, attempt TEXT UNIQUE)")
        db.executemany("INSERT INTO slots VALUES (?,?)", [(1, "batch-A"), (2, "batch-B")])
        db.execute("CREATE TABLE pending (fixes TEXT, nightly TEXT, streak INTEGER)")
        db.execute("INSERT INTO pending VALUES (?,?,0)",
                   (json.dumps(["fix1", "fix2", "fix3", "fix4"]),
                    json.dumps([f"night{i}" for i in range(500)])))
    for previous, expected in zip(("batch-A", "fix1", "fix2"), ("fix1", "fix2", "fix3")):
        if reserve(path, 1, previous) != expected:
            raise RuntimeError("unexpected dispatch")


class Jobs(unittest.TestCase):
    def test_restart(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "queue.db"
            first = get_context("spawn").Process(target=first_dispatcher, args=(path,))
            first.start()
            try:
                first.join(timeout=15)
                self.assertEqual(first.exitcode, 0)
            finally:
                if first.is_alive():
                    first.terminate()
                    first.join(timeout=5)
            # Two connections race on the same completion after the original process exits.
            gate = Barrier(2)
            with ThreadPoolExecutor(max_workers=2) as pool:
                calls = [pool.submit(reserve, path, 1, "fix3", gate) for _ in range(2)]
                self.assertCountEqual([c.result() for c in calls], ["night0", None])
            self.assertIsNone(reserve(path, 1, "fix3"))
            self.assertIsNone(reserve(path, 2, "fix3"))
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT * FROM slots ORDER BY id").fetchall(),
                                 [(1, "night0"), (2, "batch-B")])
                fixes, nightly, streak = db.execute("SELECT * FROM pending").fetchone()
                self.assertEqual((json.loads(fixes), len(json.loads(nightly)), streak),
                                 (["fix4"], 499, 0))
            self.assertEqual(reserve(path, 1, "night0"), "fix4")
            print("restart: one nightly reservation, other slot unchanged, then fix4")

    def test_continuous_fixes(self):
        for cap, expected in [(None, 0), (3, 5)]:
            queue = Queue(cap)
            running = {"slot-1": "active-A", "slot-2": "active-B"}
            starts = []
            for i in range(20):
                queue.fixes.append(f"fix-{i}")
                # Only slot 1 finishes. Leave B in place for every admission.
                del running["slot-1"]
                running["slot-1"] = queue.take()
                self.assertEqual(running["slot-2"], "active-B")
                starts.append(running["slot-1"])
            self.assertEqual([x for x in starts if isinstance(x, int)], list(range(expected)))
            self.assertEqual([x for x in starts if isinstance(x, str)],
                             [f"fix-{i}" for i in range(20 - expected)])
            if cap:
                self.assertEqual(starts[3::4], list(range(5)))
            self.assertEqual(len(queue.nightly), 500 - expected)
            print(f"limit={cap} fixes={20-expected} nightly={expected}")

    def test_one_queue_empty(self):
        queue = Queue(3)
        self.assertEqual(queue.take(), 0)
        queue.nightly.clear()
        queue.fixes.extend(["a", "b", "c", "d"])
        self.assertEqual([queue.take() for _ in range(5)], ["a", "b", "c", "d", None])

    def test_urgent(self):
        running = {"batch-A", "batch-B"}
        queue = Queue(3)
        queue.fixes.append("fix")
        started = []

        def dispatch():
            if len(running) == 2:
                return
            job = queue.take()
            running.add(job)
            started.append(job)

        dispatch()
        self.assertEqual(running, {"batch-A", "batch-B"})
        self.assertEqual(started, [])
        running.remove("batch-A")
        dispatch()
        self.assertEqual(running, {"batch-B", "fix"})
        self.assertEqual(len(queue.nightly), 500)
        running.remove("fix")
        dispatch()
        self.assertEqual(started, ["fix", 0])

    def test_headroom(self):
        # With one vCPU left the fix waits. A smaller batch cannot use the last unit.
        packed = Queue(3)
        packed.fixes.append("fix")
        self.assertIsNone(packed.take(free=1, fix_size=2))
        self.assertEqual((len(packed.nightly), list(packed.fixes)), (500, ["fix"]))
        self.assertEqual(packed.take(free=2, fix_size=2), "fix")

        # A nightly turn can only consume unreserved capacity.
        fair = Queue(3)
        fair.fixes.extend(["a", "b", "c", "d", "e"])
        for fix in ("a", "b", "c", "d"):
            self.assertEqual(fair.take(free=2, reserved=2, fix_size=2), fix)
        self.assertEqual(fair.take(free=3, reserved=2, fix_size=2), 0)
        self.assertEqual(fair.take(free=2, reserved=2, fix_size=2), "e")

        # With headroom, both existing processes finish under their original PIDs.
        queue = Queue(3)
        with ExitStack() as stack:
            jobs = [stack.enter_context(running_task()) for _ in range(2)]
            active = {job.pid: 1 for job in jobs}
            budget, reserve, size = 4, 2, 2
            free = budget - sum(active.values())
            self.assertEqual(free, 2)
            self.assertIsNone(queue.take(free=free, reserved=reserve, fix_size=size))
            queue.fixes.append("fix")
            self.assertEqual(queue.take(free=free, reserved=reserve, fix_size=size), "fix")
            self.assertEqual(len(queue.nightly), 500)
            self.assertIsNone(queue.take(free=free-size, reserved=reserve, fix_size=size))
            output = subprocess.run([sys.executable, "-I", "-c", "print(6 * 7)"],
                                    timeout=5, capture_output=True, check=True, text=True)
            self.assertEqual(output.stdout, "42\n")
            self.assertTrue(all(job.is_alive() and job.pid in active for job in jobs))
        self.assertEqual(queue.take(free=budget, reserved=reserve, fix_size=size), 0)
        self.assertEqual(len(queue.nightly), 499)
        print("fix 42 before 500 queued, two nightly PIDs completed normally, next nightly 0")

    def test_delay(self):
        local, remote = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        task = get_context("spawn").Process(target=responses, args=(remote,))
        with local, remote:
            local.settimeout(5)
            task.start()
            remote.close()
            try:
                seen = []
                for i in range(1, 6):
                    before = time.monotonic()
                    local.send(str(i).encode())
                    if i in (1, 3, 5):
                        seen.append(int(local.recv(32)))
                        self.assertGreaterEqual(time.monotonic() - before, 0.3)
                self.assertEqual(seen, [1, 3, 5])
                local.settimeout(0.1)
                with self.assertRaises(socket.timeout):
                    local.recv(32)
                local.send(b"done")
                task.join(4)
                self.assertEqual(task.exitcode, 0)
            finally:
                if task.is_alive():
                    task.terminate()
                    task.join(2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
