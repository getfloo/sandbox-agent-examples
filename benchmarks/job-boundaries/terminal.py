"""Local Linux PTY and process group checks. Only signals children of this test."""
import os
import pty
import select
import signal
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


class Commands(unittest.TestCase):
    def test_resize_and_interrupt(self):
        pid, master = pty.fork()
        if not pid:
            signal.alarm(6)
            signal.signal(signal.SIGWINCH, lambda *_: print("resize", *termios.tcgetwinsize(0), flush=True))
            signal.signal(signal.SIGINT, lambda *_: os._exit(42))
            print("ready", flush=True)
            while True:
                signal.pause()
        try:
            read_until(master, b"ready")
            termios.tcsetwinsize(master, (32, 110))
            read_until(master, b"resize 32 110")
            os.write(master, b"\x03")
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
