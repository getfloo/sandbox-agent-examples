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


class Jobs(unittest.TestCase):
    def test_urgent(self):
        running = {"batch-A", "batch-B"}
        background = deque(range(500))
        urgent = deque(["fix"])
        started = []

        def dispatch():
            if len(running) == 2:
                return
            job = (urgent or background).popleft()
            running.add(job)
            started.append(job)

        dispatch()
        self.assertEqual(running, {"batch-A", "batch-B"})
        self.assertEqual(started, [])
        running.remove("batch-A")
        dispatch()
        self.assertEqual(running, {"batch-B", "fix"})
        self.assertEqual(len(background), 500)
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
