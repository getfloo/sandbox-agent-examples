"""In-process WSGI requests with one fixed, trusted shell tool. Unix only."""
import select
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from wsgiref.util import setup_testing_defaults

SCRIPT = """
printf 'ready\\n'
read -r mode || exit 2
case "$mode" in
  valid) printf '%s\\n' "$((700 + 500))" > total.txt ;;
  wrong) printf '1199\\n' > total.txt ;;
  *) exit 3 ;;
esac
"""


class App:
    def __init__(self):
        self.state = "new"
        self.receipt = None

    def __call__(self, env, respond):
        route = env["REQUEST_METHOD"], env["PATH_INFO"]
        if route == ("GET", "/health"):
            status, text = "200 OK", "ok"
        elif env.get("REMOTE_USER") != "alice":
            status, text = "404 Not Found", "missing"
        elif route == ("POST", "/jobs/7") and self.state == "new":
            self.state = "queued"
            status, text = "202 Accepted", self.state
        elif route == ("GET", "/jobs/7"):
            status, text = "200 OK", self.receipt or self.state
        else:
            status, text = "404 Not Found", "missing"
        respond(status, [("Content-Type", "text/plain")])
        return [text.encode()]


def request(app, user, method="GET", path="/jobs/7"):
    env = {}
    setup_testing_defaults(env)
    env.update(REMOTE_USER=user, REQUEST_METHOD=method, PATH_INFO=path)
    statuses = []
    body = b"".join(app(env, lambda status, headers: statuses.append(status)))
    return int(statuses[0][:3]), body.decode()


def work(app, mode, while_running):
    if app.state != "queued":
        raise ValueError("no queued job")
    app.state = "failed"
    with TemporaryDirectory() as folder:
        with subprocess.Popen(["/bin/sh", "-c", SCRIPT], cwd=folder, env={},
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                if not select.select([proc.stdout], [], [], 5)[0] or proc.stdout.readline() != b"ready\n":
                    raise RuntimeError("shell failed to start")
                app.state = "running"
                while_running(proc)
                data = None if mode == "timeout" else (mode + "\n").encode()
                if mode == "timeout":
                    # Hold stdin open so the blocked shell hits the deadline.
                    proc.wait(timeout=.05)
                else:
                    proc.communicate(input=data, timeout=5)
                if proc.returncode == 0 and Path(folder, "total.txt").read_bytes() == b"1200\n":
                    app.receipt = "1200"
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                app.state = "done" if app.receipt else "failed"
    return Path(folder)


def replay(mode):
    app = App()

    def expect(actual, wanted):
        if actual != wanted:
            raise ValueError((actual, wanted))

    expect(request(app, "bob", "POST"), (404, "missing"))
    expect(request(app, "alice", "POST"), (202, "queued"))

    def check(proc):
        expect(proc.poll(), None)
        expect(request(app, "alice"), (200, "running"))
        expect(request(app, "bob"), (404, "missing"))
        expect(request(app, "bob", path="/health"), (200, "ok"))
        expect(proc.poll(), None)

    folder = work(app, mode, check)
    expect(folder.exists(), False)
    expect(request(app, "bob"), (404, "missing"))
    expect(request(app, "alice"), (200, "1200" if mode == "valid" else "failed"))
    return app


if __name__ == "__main__":
    for case in ("valid", "wrong", "timeout", "nonzero"):
        print(case, replay(case).state)
    print("PASS web requests during shell work, one verified report")
