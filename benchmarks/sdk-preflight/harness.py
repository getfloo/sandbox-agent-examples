# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Check a harness against the released client without a Floo account."""
import subprocess
import sys
import tempfile
from importlib.metadata import version
from unittest.mock import patch

from floo_sandbox import App, Sandbox, carrier, wire

PATH = "/work/test_total.py"
BEFORE = "total = 9 - 3\nassert total == 12\nprint(total)\n"
AFTER = BEFORE.replace("9 - 3", "9 + 3")


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def client():
    return wire.Remote(carrier.floo("fixture", "https://example.invalid", org_id="demo"))


def repair(saved_id):
    # A second client has only the recorded ID. Never substitute a fresh workspace.
    sb = Sandbox.from_id(saved_id, client=client())
    if sb.poll() is not None:
        raise ValueError("finished")
    if sb.filesystem.read_text(PATH) != BEFORE:
        raise ValueError("source changed")
    sb.filesystem.write_text(AFTER, PATH)
    p = sb.exec("python3", PATH, timeout=10)
    output = p.stdout.read().strip()
    check((p.wait(), output) == (0, "12"), "wrong result")
    return output


class Transport:
    """Synthetic server state. Only the two fixed Python snippets can run."""

    def __init__(self, case):
        self.case = case
        self.calls = []
        self.source = None

    def reply(self, kept, path, body, headers, **kwargs):
        name = path.rsplit("/", 1)[-1]
        fields, data = carrier.unpacked(body)
        if name == "direct":
            return {}, b""
        self.calls.append(name)
        if name == "app":
            return {"app_id": "app-demo"}, b""
        if name == "create":
            check(fields["timeout"] == 600, "unexpected lifetime")
            return {"sandbox_id": "sb-demo"}, b""
        check(fields["sandbox_id"] == "sb-demo", "wrong ID")
        if name == "session":
            return {}, b""
        if name == "wait":
            return {"exit_code": 0 if self.case == "finished" else None}, b""
        if name in ("write", "read"):
            check(fields["path"] == PATH, "wrong path")
            if name == "write":
                check(data in (BEFORE.encode(), AFTER.encode()), "unexpected program")
                self.source = data
                return {}, b""
            data = b"newer edit" if self.case == "source changed" else self.source
            return {"whole": len(data)}, data
        if name == "run":
            check(fields["args"] == ["python3", PATH] and fields["timeout"] == 10, "wrong command")
            with tempfile.TemporaryDirectory() as cwd:
                p = subprocess.run([sys.executable, "-I", "-"], cwd=cwd, input=self.source,
                                   capture_output=True, env={}, timeout=5)
            chunks = [[1, len(p.stdout)]] if p.stdout else []
            return dict(process_id="step", chunks=chunks, ended=True, timed_out=False,
                        returncode=p.returncode), p.stdout
        if name == "terminate":
            return {"exit_code": 0}, b""
        raise AssertionError(name)


def run(case):
    server = Transport(case)
    with patch.object(carrier, "_asked", side_effect=server.reply):
        app = App.lookup("example", client=client())
        owned = Sandbox.create(app=app, timeout=600, cpu=1, memory=512)
        try:
            owned.filesystem.write_text(BEFORE, PATH)
            check(owned.exec("python3", PATH, timeout=10).wait() == 1, "expected a failing test")
            result = repair(owned.object_id)
        except ValueError as error:
            check(case != "pass" and str(error) == case, "unexpected refusal")
        else:
            check(case == "pass" and result == "12", "unexpected success")
        finally:
            owned.terminate()
    tail = {"pass": ["read", "write", "run"], "finished": [], "source changed": ["read"]}
    expected = ["app", "create", "session", "write", "run", "session", "wait"]
    check(server.calls == expected + tail[case] + ["terminate"], server.calls)


if __name__ == "__main__":
    check(version("floo-sandbox") == "0.7.0", "use the pinned SDK")
    with patch("socket.socket.connect", side_effect=AssertionError("network disabled")):
        for scenario in ("pass", "source changed", "finished"):
            run(scenario)
    print("exit 1 -> reconnect -> exit 0, total 12")
    print("changed source and finished workspace refused, no replacement created")
