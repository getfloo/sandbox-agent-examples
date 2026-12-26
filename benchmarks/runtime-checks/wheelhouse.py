"""Check one transitive dependency before and after moving a wheelhouse."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from london import build

# Trusted metadata for these two generated Linux/macOS fixtures, kept outside
# the simulated mirror. Never approve a new hash just because an install failed.
APP = "brief-fixture==1.0 --hash=sha256:d5dce052812e8e0ee6a0eee1621d5451b6872d0d44b96c252fe3e26ca8a23038\n"
DEP = "clock-fixture==1.0 --hash=sha256:690a972500bd1c810fb957453e81e606021487d3ad121f8c1c49b063240286e5\n"

# This guard observes the Python installer process. It is not an OS firewall.
PIP = """
import os, runpy, sys
def guard(event, args):
    if event in ('socket.connect', 'socket.getaddrinfo'):
        os._exit(82)
sys.addaudithook(guard)
installed = sys.argv.pop(1)
if installed:
    sys.path.insert(0, installed)
runpy.run_module('pip', run_name='__main__')
"""


def pip(action, source, lock, dest, expected=None, *, installed=None, ignore=False):
    output = ["--dest", dest] if action == "download" else ["--ignore-installed", "--target", dest]
    if installed is not None:
        # Expose only the simulated prior install to the resolver. Never modify it.
        output = ["--dry-run", "--report", dest]
        if ignore:
            output.append("--ignore-installed")
    result = subprocess.run([
        sys.executable, "-I", "-c", PIP, installed or "", "--isolated", "--disable-pip-version-check",
        action, "--no-cache-dir", "--no-index", "--find-links", source,
        "--only-binary=:all:", "--require-hashes", "-r", lock, *output,
    ], cwd=lock.parent, env={"PIP_CONFIG_FILE": os.devnull, "HOME": str(lock.parent),
                             "PATH": os.defpath}, text=True, capture_output=True, timeout=30)
    if result.returncode == 82:
        raise RuntimeError("installer attempted a socket connection or DNS lookup")
    if expected is None:
        result.check_returncode()
    elif not result.returncode or expected not in result.stderr.lower() or dest.exists():
        raise RuntimeError((action, result.stderr))


def main():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        mirror, stage = root / "mirror", root / "staged"
        mirror.mkdir()
        dep = build(mirror)
        app = build(mirror, "brief_fixture", b"from clock_fixture import convert\n",
                    ("clock-fixture>=1",))
        lock = root / "requirements.txt"
        lock.write_text(APP + DEP)
        pip("download", mirror, lock, stage)
        if {p.name for p in stage.iterdir()} != {dep.name, app.name}:
            raise RuntimeError("wrong staged set")
        mirror.rename(root / "disconnected")
        target = root / "approved"
        pip("install", stage, lock, target)
        subprocess.run([sys.executable, "-IS", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from brief_fixture import convert
if convert('2026-10-25T01:30') != ('01:30 +0000', 1):
    raise RuntimeError("wrong result")
""", target], cwd=root, check=True, timeout=10)
        print("2 staged, 2 installed, London fold=1")

        # Simulate a previous job leaving only the dependency installed.
        previous = root / "previous"
        lock.write_text(DEP)
        pip("install", stage, lock, previous)
        lock.write_text(APP)
        pip("install", stage, lock, root / "unlocked", "pinned")
        lock.write_text(APP + DEP)
        staged_dep = stage / dep.name
        staged_dep.write_bytes(staged_dep.read_bytes() + b"x")
        pip("install", stage, lock, root / "changed", "hashes")
        staged_dep.unlink()
        report = root / "plan.json"
        pip("install", stage, lock, report, installed=previous)
        plan = json.loads(report.read_text())["install"]
        names = [item["metadata"]["name"].replace("_", "-").lower() for item in plan]
        if names != ["brief-fixture"]:
            raise RuntimeError("expected the preinstalled clock dependency to mask its absence")
        print("reused environment would install only brief-fixture despite missing clock wheel")
        pip("install", stage, lock, root / "clean-plan.json", "no matching distribution",
            installed=previous, ignore=True)
        print("same resolver with --ignore-installed rejected the missing wheel")
        pip("install", stage, lock, root / "missing", "no matching distribution")
        print("rejected unpinned, changed and missing dependency")


if __name__ == "__main__":
    main()
