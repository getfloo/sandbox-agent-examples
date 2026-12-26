"""An application queue, and a separate deterministic two-process fault test."""
from collections import deque
from multiprocessing import get_context
import socket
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
    """A single dispatcher. Ask for work only when a slot becomes free."""

    def __init__(self, limit):
        self.nightly = deque(range(500))
        self.fixes = deque()
        self.limit = limit
        self.streak = 0

    def take(self):
        if self.fixes and (not self.nightly or self.limit is None or self.streak < self.limit):
            self.streak += 1
            return self.fixes.popleft()
        self.streak = 0
        return self.nightly.popleft() if self.nightly else None


class Jobs(unittest.TestCase):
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
