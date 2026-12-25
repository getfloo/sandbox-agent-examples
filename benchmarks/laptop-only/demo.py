"""Generated inputs only. No service, model, upload or telemetry client."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory

IMAGE = "python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3"
FILES = {
    "receipts.csv": b"id,cents,memo\nA,1250,LOCAL-NAME\nB,2450,LOCAL-NOTE\n",
    "statement.csv": b"id,cents,memo\nA,1250,LOCAL-STORE\nB,2500,LOCAL-MERCHANT\n",
}
MAX_BYTES = 4096


def digest(data):
    return sha256(data).hexdigest()


def stage(root, approved):
    """The trusted controller owns the directory and the approved byte digests."""
    if set(approved) != set(FILES):
        raise ValueError("unapproved selection")
    payload = {}
    folder = os.open(root, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        for name in FILES:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open(name, flags, dir_fd=folder), "rb") as source:
                info = os.fstat(source.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError("expected one regular file")
                data = source.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES or digest(data) != approved[name]:
                raise ValueError("input size or revision changed")
            payload[name] = data.decode("utf-8")
    finally:
        os.close(folder)
    return json.dumps(payload, sort_keys=True).encode()


def local_endpoint(endpoint):
    if not endpoint.startswith("unix:///") or "\n" in endpoint:
        raise ValueError("requires a verified local Unix socket")
    if not Path(endpoint[7:]).is_socket():
        raise ValueError("missing engine socket")
    return endpoint


def run_local(payload, config):
    if os.environ.get("DOCKER_HOST") or os.environ.get("DOCKER_CONTEXT"):
        raise ValueError("use a verified local context without environment overrides")
    endpoint = local_endpoint(subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        text=True, timeout=10).strip())

    def docker(*args, data=None):
        return subprocess.run(
            ["docker", "--host", endpoint, "--config", str(config), *args],
            env={"PATH": os.environ["PATH"], "HOME": str(config)},
            input=data, capture_output=True, timeout=30, check=True,
        ).stdout

    parser = Path(__file__).with_name("parse.py").read_text()
    cid = docker("create", "-i", "--pull=never", "--network=none", "--read-only",
                 "--log-driver=none", "--user=65534:65534", "--cap-drop=ALL",
                 "--security-opt=no-new-privileges", "--memory=128m", "--pids-limit=32",
                 IMAGE, "python", "-IB", "-c", parser).decode().strip()
    try:
        box, = json.loads(docker("inspect", cid))
        opts = box["HostConfig"]
        if (opts["NetworkMode"] != "none" or not opts["ReadonlyRootfs"]
                or opts["LogConfig"]["Type"] != "none" or box["Mounts"]):
            raise RuntimeError("container settings differ")
        # No input bytes are passed to Docker until the settings match.
        return json.loads(docker("start", "-ai", cid, data=payload))
    finally:
        docker("rm", "-f", cid)
        if docker("ps", "-aq", "--filter", "id=" + cid):
            raise RuntimeError("cleanup failed")


@dataclass(frozen=True)
class Approval:
    sha: str
    recipient: str
    purpose: str


def prepare(policy, data, recipient, purpose, approval):
    """Illustrate an app-level gate. No send function exists."""
    if policy != "reviewed-summary" or approval != Approval(digest(data), recipient, purpose):
        raise PermissionError("no matching permission")
    if data not in (b'{"balanced":false}', b'{"balanced":true}'):
        raise ValueError("unexpected summary fields")
    return data


def main():
    os.environ["LAPTOP_TEST_MARKER"] = "controller-only"
    approved = {k: digest(v) for k, v in FILES.items()}
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        config = root / "config"
        config.mkdir()
        inbox = root / "inbox"
        inbox.mkdir()
        for name, content in FILES.items():
            (inbox / name).write_bytes(content)
        (inbox / "unrelated.txt").write_text("SKIP-THIS-NOTE")
        report = run_local(stage(inbox, approved), config)
        if report != {"B": 50}:
            raise RuntimeError("unexpected reconciliation")
        # This local report is private. Strict mode refuses even a one-bit summary.
        summary = json.dumps({"balanced": not report}, separators=(",", ":")).encode()
        approval = Approval(digest(summary), "demo-review", "layout")
        try:
            prepare("local-only", summary, "demo-review", "layout", approval)
        except PermissionError:
            pass
        else:
            raise RuntimeError("strict policy allowed a handoff")
    if root.exists():
        raise RuntimeError("temporary folder remains")
    print("PASS: two selected files, one expected mismatch, strict export denied")
    print("PASS: loopback only, no host mounts, container and temporary folder removed")


if __name__ == "__main__":
    main()
