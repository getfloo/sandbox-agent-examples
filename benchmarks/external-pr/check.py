"""Local controller test for synthetic guest.py only. No hosted calls."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import BadZipFile, ZipFile, ZIP_STORED
import os
import select
import subprocess as sp

IMAGE = "python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3"
PIN = "8e667eddc98ef0774e695631a8c5a60681440d4236c7ccf572c2fe8f9e8f7aac"
CAP = 4096


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def result(data):
    """Accept only the exact small result. No archive paths reach the filesystem."""
    if len(data) > CAP:
        return False
    try:
        with ZipFile(BytesIO(data)) as z:
            files = z.infolist()
            if len(files) != 1:
                return False
            item = files[0]
            if (item.orig_filename != "result.json" or item.file_size > 64
                    or item.compress_type != ZIP_STORED or item.flag_bits):
                return False
            with z.open(item) as f:
                return f.read(65) == b'{"answer":42}'
    except (BadZipFile, ValueError, EOFError, NotImplementedError):
        return False


def archive(value, extra=False):
    b = BytesIO()
    with ZipFile(b, "w") as z:
        z.writestr("result.json", value)
        if extra:
            z.writestr("extra.txt", "extra")
    return b.getvalue()


def docker(*args):
    return sp.check_output(["docker", *args], text=True, timeout=30).strip()


def observe(proc, mode):
    # The controller counts bytes while draining the stream. Never print guest data.
    buf = bytearray()
    deadline = monotonic() + 15
    while True:
        remaining = max(0, deadline - monotonic())
        if not select.select([proc.stdout], [], [], remaining)[0]:
            require(buf == b"ready\n" and proc.poll() is None, "guest never ready")
            return "expired"
        block = os.read(proc.stdout.fileno(), CAP + 1 - len(buf))
        if not block:
            if proc.wait(timeout=5) != 0:
                require(buf == b"fixture failure\n", "unexpected process failure")
                return "failed"
            return "passed" if result(buf) else "invalid"
        buf.extend(block)
        if len(buf) > CAP:
            return "overflow"
        if buf == b"ready\n":
            require(proc.poll() is None, "guest already exited")
            if mode == "cancel":
                return "cancelled"
            if mode == "deadline":
                deadline = monotonic() + 0.2


def attempt(src, deps, mode, ids):
    if sha256((deps / "example.py").read_bytes()).hexdigest() != PIN:
        return "pin mismatch"
    cid = docker(
        "create", "--pull=never", "--network=none", "--read-only",
        "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
        "--tmpfs", "/tmp:rw,size=8m,mode=1777", "--log-driver=none",
        "-v", f"{src}:/src:ro", "-v", f"{deps}:/deps:ro",
        IMAGE, "python", "-IB", "/src/guest.py", mode,
    )
    try:
        require(docker("inspect", "-f", "{{.HostConfig.NetworkMode}}", cid) == "none",
                "expected network none")
        require(cid and cid not in ids, "reused container")
        ids.add(cid)
        with sp.Popen(["docker", "start", "-a", cid], stdout=sp.PIPE,
                      stderr=sp.STDOUT) as proc:
            try:
                return observe(proc, mode)
            finally:
                if proc.poll() is None:
                    proc.terminate()  # stop the local attach client
                    try:
                        proc.wait(timeout=3)
                    except sp.TimeoutExpired:
                        proc.kill()
    finally:
        docker("rm", "-f", cid)
        require(not docker("ps", "-aq", "--filter", f"id={cid}"), "cleanup failed")


def handoff(events):
    # Simulate authenticated controller records, never populated from the ZIP.
    old = ("demo/web", 7, "a" * 40)
    current = ("demo/web", 7, "b" * 40)
    other = ("demo/api", 7, "b" * 40)
    history = {(old, 1): events[0], (old, 2): events[1]}
    previews = {current[:2]: (current, 1), other[:2]: (other, 1)}

    def retire(key):
        identity, _ = key
        if previews.get(identity[:2]) == key:
            del previews[identity[:2]]

    def eligible(identity, approved, head=current):
        # Privileged integration uses a separate reviewed revision, never fork outputs.
        return (identity in approved and identity == head
                and history.get((identity, 1)) == "passed")

    require(not eligible(old, {old}, old), "retry erased first failure")
    retire((old, 2))
    require(len(previews) == 2, "late cleanup removed another preview")
    require(not eligible(old, {old}), "superseded revision")
    history[(current, 1)] = "passed"  # simulated first pass on the new head
    require(not eligible(current, {old, other}), "approval crossed a revision or repo")
    require(eligible(current, {current}), "reviewed revision rejected")
    retire((current, 2))
    require(len(previews) == 2, "wrong attempt retired a preview")
    retire((current, 1))
    require(previews == {other[:2]: (other, 1)}, "cross-repository cleanup")
    print("retry recorded separately, stale approval and preview cleanup blocked")


def replay(root):
    os.environ["DEMO_CANARY"] = "controller-only"
    src, deps = root / "src", root / "deps"
    for folder in (src, deps):
        folder.mkdir()
    code = Path(__file__).with_name("guest.py").read_bytes()
    (src / "guest.py").write_bytes(code)
    package = deps / "example.py"
    package.write_bytes(b"def twice(n): return n * 2\n")
    ids = set()
    events = []
    for mode, expected in [("fail", "failed"), ("pass", "passed"),
                           ("cancel", "cancelled"), ("deadline", "expired"),
                           ("loud", "overflow")]:
        status = attempt(src, deps, mode, ids)
        require(status == expected, (mode, status))
        events.append(status)
    require(len(ids) == 5, "missing job")
    require((src / "guest.py").read_bytes() == code, "source changed")
    require(sha256(package.read_bytes()).hexdigest() == PIN, "cache changed")
    package.write_bytes(b"changed pin fixture")
    require(attempt(src, deps, "pass", ids) == "pin mismatch" and len(ids) == 5,
            "started after dependency drift")
    print("five fresh jobs removed:", ", ".join(events))
    print("changed dependency: zero extra starts")
    handoff(events)
    good = b'{"answer":42}'
    bad = [archive(good)[:-10], archive(good, True), archive(b"x" * 65),
           archive(b'{"answer":41}'), archive(good) + b"x" * CAP]
    require(result(archive(good)) and not any(map(result, bad)), "report contract")
    print("one exact report accepted, five invalid reports rejected")


if __name__ == "__main__":
    with TemporaryDirectory(dir="/tmp") as tmp:
        replay(Path(tmp).resolve())
