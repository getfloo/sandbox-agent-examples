"""Linux-only deadline replay. Run as PID 1 in a new disposable container."""
import os
import select
import signal
import subprocess
import sys
import time
from contextlib import ExitStack


def require(test, message):
    if not test:
        raise RuntimeError(message)


def receive(fd):
    require(select.select([fd], [], [], 3)[0], "missing child message")
    data = os.read(fd, 256)
    require(data, "unexpected end of pipe")
    return tuple(map(int, data.split()))


def cpu_after_exit(exited, first, last):
    if not first or not last:
        return None
    pid, t0, cpu0 = first
    other, t1, cpu1 = last
    if pid != other or not exited < t0 < t1 or cpu1 < cpu0:
        return None
    return cpu1 - cpu0


def child(out, trigger, separate):
    signal.alarm(6)
    if separate:
        os.setsid()
    else:
        os.setpgid(0, 0)
    pid = os.getpid()
    os.write(out, str(pid).encode())
    for turn in range(2):
        if os.read(trigger, 1) != b"+":
            os._exit(2)
        if turn:
            sum(range(100_000))
        os.write(out, f"{pid} {time.monotonic_ns()} {time.process_time_ns()}".encode())
    signal.pause()


def command(channels):
    signal.alarm(6)
    os.setsid()
    for separate, (out, trigger) in enumerate(channels):
        if not os.fork():
            child(out, trigger, separate)
            os._exit(1)
    signal.pause()


def wait_for_exit(pid, handle):
    require(select.select([handle], [], [], 3)[0], "exit not observed")
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])


def run():
    require(sys.platform == "linux" and os.getpid() == 1 and os.getuid() != 0,
            "use the documented unprivileged container without --init")
    with ExitStack() as scope:
        def pipe():
            pair = os.pipe()
            for fd in pair:
                scope.callback(os.close, fd)
            return pair

        def watch(pid):
            fd = os.pidfd_open(pid)
            scope.callback(os.close, fd)
            return fd

        # A test-only preview in its own session must still answer after cleanup.
        preview = scope.enter_context(subprocess.Popen(
            [sys.executable, "-I", "-c",
             "import signal; signal.alarm(7); print('up', flush=True); print(input(), flush=True)"],
            start_new_session=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE))
        require(preview.stdout.readline() == b"up\n", "preview not ready")
        (same, out1), (other, out2), (trigger, send) = pipe(), pipe(), pipe()
        parent = os.fork()
        if not parent:
            try:
                command([(out1, trigger), (out2, trigger)])
            finally:
                os._exit(1)
        leader = watch(parent)
        sibling, = receive(same)
        survivor, = receive(other)
        grouped, independent = watch(sibling), watch(survivor)
        require(os.getsid(parent) == os.getsid(sibling) == parent, "wrong session")
        require(os.getpgid(parent) == parent and os.getpgid(sibling) == sibling,
                "expected two known groups")
        require(os.getsid(survivor) == survivor, "expected separate session")

        # Only target the two groups we created and verified in the job session.
        require(not select.select([leader], [], [], 0.1)[0], "job exited before deadline")
        deadline = time.monotonic_ns()
        for group in (sibling, parent):
            os.killpg(group, signal.SIGKILL)
        require(wait_for_exit(parent, leader) == -signal.SIGKILL, "parent still running")
        exited = time.monotonic_ns()
        require(wait_for_exit(sibling, grouped) == -signal.SIGKILL, "second group still running")

        # PID 1 adopts both children. Request samples only after reaping the parent.
        def sample():
            require(not select.select([independent], [], [], 0)[0], "original child exited")
            os.write(send, b"+")
            row = receive(other)
            require(row[0] == survivor, "wrong child")
            return row

        first, last = sample(), sample()
        delta = cpu_after_exit(exited, first, last)
        require(deadline < exited and delta is not None and delta > 0, "no CPU evidence")
        for invalid in (None, (parent, *last[1:]), first):
            require(cpu_after_exit(exited, first, invalid) is None, "invalid evidence accepted")
        require(cpu_after_exit(first[1], first, last) is None, "early sample accepted")
        require(cpu_after_exit(exited, first, (*last[:2], first[2])) == 0, "flat clock")
        signal.pidfd_send_signal(independent, signal.SIGTERM)
        require(wait_for_exit(survivor, independent) == -signal.SIGTERM, "cleanup unconfirmed")
        cleanup = time.monotonic_ns()
        require(cleanup > last[1], "incorrect event order")
        require(preview.communicate(b"still here\n", timeout=2)[0] == b"still here\n"
                and preview.returncode == 0, "preview interrupted")
        print("local ns since deadline:", "parent_exit_observed", exited - deadline,
              "samples", first[1] - deadline, last[1] - deadline,
              "child_cpu_delta", delta, "cleanup_observed", cleanup - deadline)
        print("two command groups stopped, separate child reaped, preview answered")


if __name__ == "__main__":
    run()
