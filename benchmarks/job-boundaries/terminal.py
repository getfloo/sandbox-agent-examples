"""Local Linux PTY and process group checks. Only signals children of this test."""
import os
import pty
import select
import signal
import socket
import subprocess
import sys
import termios
import time
import unittest


def read_until(fd, expected):
    data = b""
    until = time.monotonic() + 4
    while expected not in data:
        if not select.select([fd], [], [], max(0, until - time.monotonic()))[0]:
            raise TimeoutError(expected)
        chunk = os.read(fd, 512)
        if not chunk or len(data) > 4096:
            raise RuntimeError("unexpected terminal output")
        data += chunk


class Bridge:
    """One controller holds the PTY. Each viewer connection has its own generation."""

    def __init__(self, master):
        self.master = master
        self.generation = 0
        self.sequence = 0

    def connect(self):
        self.generation += 1
        self.sequence = 0
        return self.generation

    def interrupt(self, generation, data):
        if generation != self.generation or data != b"\x03":
            return False
        return os.write(self.master, data) == 1

    def resize(self, generation, sequence, rows, columns):
        if generation != self.generation or sequence <= self.sequence:
            return False
        termios.tcsetwinsize(self.master, (rows, columns))
        self.sequence = sequence
        return True


def dimensions(viewer, bridge, rows, cols):
    # Synchronous Unix socket pair, one fixed-size frame per connection.
    viewer.sendall(bytes((rows, cols)))
    return tuple(bridge.recv(2, socket.MSG_WAITALL))


class Commands(unittest.TestCase):
    def test_resize_and_interrupt(self):
        pid, master = pty.fork()
        if not pid:
            signal.alarm(8)
            signal.signal(signal.SIGWINCH, lambda *_: print(
                "resize", os.getpid(), *termios.tcgetwinsize(0), flush=True))
            signal.signal(signal.SIGINT, lambda *_: os._exit(42))
            print("ready", flush=True)
            while True:
                signal.pause()
        try:
            read_until(master, b"ready")
            bridge = Bridge(master)
            first, peer = socket.socketpair()
            with first, peer:
                original = bridge.connect()
                self.assertTrue(bridge.resize(original, 1, *dimensions(first, peer, 32, 110)))
                read_until(master, f"resize {pid} 32 110".encode())
            second, peer = socket.socketpair()
            with second, peer:
                current = bridge.connect()
                self.assertTrue(bridge.resize(current, 1, *dimensions(second, peer, 40, 132)))
                read_until(master, f"resize {pid} 40 132".encode())
                self.assertFalse(bridge.resize(original, 2, 24, 80))
                self.assertFalse(bridge.resize(current, 1, 24, 80))
                self.assertEqual(termios.tcgetwinsize(master), (40, 132))
                self.assertFalse(bridge.interrupt(original, b"\x03"))
                second.sendall(b"\x03")
                self.assertTrue(bridge.interrupt(current, peer.recv(1)))
        finally:
            _, status = os.waitpid(pid, 0)
            os.close(master)
        self.assertEqual(os.waitstatus_to_exitcode(status), 42)

    def test_cancel_group(self):
        # A supervisor receives the group signal and reaps its separate-session child.
        supervisor = """
import signal, subprocess, time, sys
stop = None
def interrupted(*args):
    global stop
    stop = time.monotonic_ns()
signal.signal(signal.SIGTERM, interrupted)
worker = """
        sampler = """import time
end = time.monotonic() + 5
while time.monotonic() < end:
    print(time.monotonic_ns(), time.process_time_ns(), flush=True)
    time.sleep(0.04)
"""
        supervisor += repr(sampler) + """
with subprocess.Popen([sys.executable, '-I', '-c', worker],
                      stdout=subprocess.PIPE, start_new_session=True) as child:
    try:
        first = child.stdout.readline()
        if not first:
            sys.exit(1)
        print('ready', flush=True)
        samples = []
        for line in child.stdout:
            wall, cpu = map(int, line.split())
            if stop and wall > stop:
                samples.append(cpu)
            if len(samples) == 2:
                break
        if len(samples) != 2 or samples[1] <= samples[0]:
            sys.exit(2)
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=2)
"""
        with subprocess.Popen([sys.executable, "-I", "-c", supervisor],
                              stdout=subprocess.PIPE, start_new_session=True) as task:
            try:
                self.assertEqual(task.stdout.readline(), b"ready\n")
                with self.assertRaises(subprocess.TimeoutExpired):
                    task.wait(timeout=0.1)
                os.killpg(task.pid, signal.SIGTERM)
                self.assertEqual(task.wait(timeout=4), 0)
            finally:
                if task.poll() is None:
                    task.kill()


if __name__ == "__main__":
    unittest.main(verbosity=2)
