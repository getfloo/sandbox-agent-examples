"""Local synthetic job. The control socket is a test seam, never exposed off-machine."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import uuid

HERE = Path(__file__).resolve()
SOURCE = b"amount\n400\n600\n250\n"
DIGEST = hashlib.sha256(SOURCE).hexdigest()


def write(path, obj):
    tmp = Path(path).with_suffix(".tmp")
    tmp.write_text(json.dumps(obj))
    tmp.replace(path)


def launch(folder):
    # Single local owner. A missing reply leaves the claim in place.
    with (folder / "claimed").open("x") as f:
        f.write("report-7")
    return subprocess.Popen([sys.executable, "-I", str(HERE), "run"], cwd=folder, env={})


def run():
    # A local fixture stands in for the download. No progress is persisted.
    data = Path("input.csv").read_bytes()
    identity = dict(job="report-7", attempt="a1", pid=os.getpid(), marker=uuid.uuid4().hex,
                    source=hashlib.sha256(data).hexdigest())
    total = sum(map(int, data.splitlines()[1:]))
    with socket.socket(socket.AF_UNIX) as server:
        server.bind("control.sock")
        server.listen()
        write("started.json", identity)
        deadline = time.monotonic() + 15
        elapsed = 0
        previous = None
        while elapsed < 7200:
            server.settimeout(max(0.01, deadline - time.monotonic()))
            if time.monotonic() >= deadline:
                raise TimeoutError("fixture supervisor disappeared")
            conn, _ = server.accept()
            with conn:
                conn.settimeout(2)
                with conn.makefile("rb") as reader:
                    line = reader.readline(512)
                if not line:
                    continue
                request = json.loads(line)
                if "advance" in request:
                    elapsed = request["advance"]  # synthetic clock controlled by the test
                if elapsed == 7200:
                    write("result.json", dict(**identity, total=total))
                response = dict(**identity, nonce=request["nonce"], seconds=elapsed, previous=previous)
                previous = request["nonce"]
                try:
                    conn.sendall(json.dumps(response).encode())
                except (BrokenPipeError, ConnectionResetError):
                    pass  # losing a reader never starts another job


def exchange(nonce, advance=None, drop=False):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        client.connect("control.sock")
        request = dict(nonce=nonce)
        if advance is not None:
            request["advance"] = advance
        client.sendall(json.dumps(request).encode() + b"\n")
        if drop:
            return
        with client.makefile("rb") as reader:
            return json.loads(reader.read(1024))


def observe(folder, action="status"):
    # Each call starts a fresh reader process, never another copy of the job.
    if action not in ("status", "drop", "late", "finish"):
        raise ValueError("unknown reader action")
    nonce = uuid.uuid4().hex
    text = subprocess.check_output([sys.executable, "-I", str(HERE), action, nonce],
                                   cwd=folder, env={}, timeout=6, text=True)
    return nonce, json.loads(text)


def current(expected, nonce, reply):
    return (expected.get("source") == DIGEST and reply is not None
            and reply.get("nonce") == nonce
            and all(reply.get(k) == v for k, v in expected.items()))


def accepted(folder, expected, exit_code):
    try:
        result = json.loads((folder / "result.json").read_text())
    except (OSError, ValueError):
        return False
    return (expected["source"] == DIGEST and exit_code == 0
            and result == dict(**expected, total=1250))


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "run":
        run()
    else:
        step = {"status": None, "drop": None, "late": 7199, "finish": 7200}[action]
        try:
            response = exchange(sys.argv[2], step, action == "drop")
        except (OSError, ValueError):
            response = None
        print(json.dumps(response))
