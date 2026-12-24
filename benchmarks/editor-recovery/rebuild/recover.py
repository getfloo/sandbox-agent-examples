"""Reproduce a version-ordering repair after replacing its Python environment."""

import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WHEEL = "packaging-25.0-py3-none-any.whl"
LOCK = b"packaging==25.0 --hash=sha256:29572ef2b1f17581046b3a2227d5c611fb25ec70ca1ba8554b24b0e69331a484\n"
BASE = b'print(max(["9.9", "10.0"]))\n'
FIX = b'from packaging.version import Version\nprint(max(["9.9", "10.0"], key=Version))\n'


class Invalid(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Invalid(message)


def run(folder, *args):
    env = dict(
        PATH=os.environ.get("PATH", os.defpath),
        HOME=str(folder),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        PIP_CONFIG_FILE=os.devnull,
    )
    result = subprocess.run(
        args, cwd=folder, env=env, capture_output=True, timeout=60, check=True
    )
    return result.stdout


def seed(repo):
    repo.mkdir()
    run(repo, "git", "init", "--template=", "-q")
    (repo / "latest.py").write_bytes(BASE)
    (repo / "requirements.txt").write_bytes((HERE / "requirements.txt").read_bytes())
    run(repo, "git", "add", "latest.py", "requirements.txt")
    commit_all(repo, "Original comparison")
    return run(repo, "git", "rev-parse", "HEAD").strip().decode()


def commit_all(repo, message):
    run(
        repo, "git", "-c", "user.name=Example", "-c", "user.email=fixture@example.invalid",
        "commit", "-qam", message,
    )


def checkout(repo, work, commit):
    run(work, "git", "clone", "--no-checkout", "--no-local", "-q", repo, ".")
    run(work, "git", "checkout", "-q", "--detach", commit)
    require(run(work, "git", "rev-parse", "HEAD").strip().decode() == commit, "base changed")
    run(work, sys.executable, "-I", "-m", "venv", ".venv")
    return work / ".venv/bin/python"


def check_inputs(work, wheels):
    require((work / "requirements.txt").read_bytes() == LOCK, "lock changed")
    path = wheels / WHEEL
    require(path.is_file(), "missing wheel, run the download command first")
    expected = LOCK.decode().strip().split("sha256:")[1]
    require(hashlib.sha256(path.read_bytes()).hexdigest() == expected, "wheel changed")


def install(work, python, wheels):
    check_inputs(work, wheels)
    run(
        work, python, "-I", "-m", "pip", "--isolated", "install",
        "--disable-pip-version-check", "--no-index", "--no-cache-dir",
        "--only-binary=:all:", "--require-hashes", "--find-links", wheels,
        "-r", "requirements.txt",
    )
    version = run(work, python, "-I", "-c", "import packaging; print(packaging.__version__)")
    require(version == b"25.0\n", "wrong distribution")


def verify(work, python):
    require(run(work, python, "-I", "latest.py") == b"10.0\n", "wrong release")


def apply_patch(work, patch, digest):
    require(hashlib.sha256(patch.read_bytes()).digest() == digest, "patch changed")
    run(work, "git", "apply", "--check", patch)
    run(work, "git", "apply", patch)
    require((work / "latest.py").read_bytes() == FIX, "unexpected patch result")


def replay(wheels=HERE / "wheelhouse"):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        repo, patch = root / "repo", root / "repair.diff"
        commit = seed(repo)
        with tempfile.TemporaryDirectory(dir=root) as original:
            first = Path(original)
            python = checkout(repo, first, commit)
            require(run(first, python, "-I", "latest.py") == b"9.9\n", "baseline changed")
            install(first, python, wheels)
            (first / "latest.py").write_bytes(FIX)
            verify(first, python)
            patch.write_bytes(run(first, "git", "diff", "--", "latest.py"))
            digest = hashlib.sha256(patch.read_bytes()).digest()
            verify(first, python)
            print("Same workspace: 9.9 -> 10.0, fresh process passed")

        require(not first.exists(), "original workspace still exists")
        (repo / "latest.py").write_bytes(b"print('new branch head')\n")
        commit_all(repo, "Move branch head")
        require(run(repo, "git", "rev-parse", "HEAD").strip().decode() != commit, "head unchanged")
        with tempfile.TemporaryDirectory(dir=root) as replacement:
            second = Path(replacement)
            python = checkout(repo, second, commit)
            apply_patch(second, patch, digest)
            try:
                verify(second, python)
            except subprocess.CalledProcessError as exc:
                require(
                    b"ModuleNotFoundError: No module named 'packaging'" in exc.stderr,
                    "unexpected failure",
                )
            else:
                raise Invalid("fresh environment already contains packaging")
            print("Replacement: patch applied, packaging missing")
            install(second, python, wheels)
            verify(second, python)
            print("PASS: packaging 25.0 restored offline, result 10.0")


if __name__ == "__main__":
    replay()
