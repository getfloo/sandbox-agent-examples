"""Grade one fixed patch twice. Never run arbitrary submissions with this demo."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

IMAGE = "python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3"
ORIGINAL = b"def total(items):\n    return sum(set(items))\n"
REPAIRED = ORIGINAL.replace(b"set(items)", b"items")
CASES = {"a": [2, 2, 1], "b": [], "c": [-1, 4]}
ANSWERS = {"a": 5, "b": 0, "c": 3}
WORKER = """
import json, sys
from pathlib import Path
root = Path.cwd()
if list(root.iterdir()):
    raise RuntimeError("expected a fresh work directory")
task = json.load(sys.stdin)
if set(task) != {"source", "inputs"}:
    raise RuntimeError("unexpected task fields")
(root / "task.py").write_text(task["source"])
(root / "marker").write_text("used")
sys.path.insert(0, str(root))
from task import total
print(json.dumps([[key, total(items)] for key, items in task["inputs"].items()]))
"""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(directory, *args, data=None):
    env = dict(PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_DATE="2025-01-01T00:00:00Z", GIT_COMMITTER_DATE="2025-01-01T00:00:00Z",
               GIT_DEFAULT_HASH="sha1")
    return subprocess.check_output(
        ["git", "-c", "user.name=Example", "-c", "user.email=demo@example.invalid",
         "-c", "commit.gpgsign=false", *args], cwd=directory, env=env, input=data,
    )


def package(repo, commit, selection):
    if selection != ["task.py"]:
        raise ValueError("unexpected export")
    source = git(repo, "show", commit + ":task.py")
    if source != ORIGINAL:
        raise ValueError("wrong base")
    return source


def attempt(source, patch, submitted):
    with TemporaryDirectory() as directory:
        task = Path(directory) / "task.py"
        task.write_bytes(source)
        git(directory, "apply", "--no-index", "-", data=patch)
        if task.read_bytes() != REPAIRED or set(Path(directory).iterdir()) != {task}:
            raise ValueError("unapproved fixture")
        payload = json.dumps({"source": task.read_text(), "inputs": CASES}).encode()
    raw = subprocess.check_output(
        ["docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
         "--tmpfs", "/work:size=1m", "-w", "/work", "-i", IMAGE, "python", "-IB", "-c", WORKER],
        input=payload, timeout=30,
    )
    return submitted, json.loads(raw)


def grade(receipt, expected):
    identity, rows = receipt
    if identity != expected:
        raise ValueError("wrong attempt or definition")
    seen = {}
    for key, answer in rows:
        if key in seen or key not in ANSWERS or type(answer) is not int:
            raise ValueError("invalid prediction")
        seen[key] = answer
    if seen.keys() != ANSWERS.keys():
        raise ValueError("missing case")
    return sum(seen[key] == value for key, value in ANSWERS.items())


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid result accepted")


def main():
    if os.getenv("DOCKER_HOST") or os.getenv("DOCKER_CONTEXT"):
        raise RuntimeError("use a local Docker engine")
    endpoint = subprocess.check_output(["docker", "context", "inspect", "--format",
                                        "{{.Endpoints.docker.Host}}"], text=True)
    if not endpoint.startswith("unix://"):
        raise RuntimeError("check the Docker context")
    with TemporaryDirectory() as directory:
        repo = Path(directory)
        git(repo, "init", "-q")
        (repo / "task.py").write_bytes(ORIGINAL)
        (repo / "answers.json").write_text(json.dumps(ANSWERS))
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "synthetic task")
        base = git(repo, "rev-parse", "HEAD").decode().strip()
        (repo / "task.py").write_bytes(REPAIRED)
        patch = git(repo, "diff", "--", "task.py")
        reject(package, repo, base, ["task.py", "answers.json"])
        inputs = sha(json.dumps(CASES, sort_keys=True).encode())
        rubric = sha(json.dumps(ANSWERS, sort_keys=True).encode())
        definition = (base, sha(patch), IMAGE, inputs, rubric, "exact-integer-v1")
        for number in (1, 2):
            # The controller binds the response to its own invocation.
            key = (number, definition)
            receipt = attempt(package(repo, base, ["task.py"]), patch, key)
            if grade(receipt, key) != 3:
                raise AssertionError("unexpected score")
            print(f"attempt {number}: fresh directory, 3/3")
            if number == 1:
                first = receipt
        reject(grade, first, key)
        reject(grade, receipt, (2, definition[:-1] + ("v2",)))
        rows = receipt[1]
        reject(grade, (key, rows[:-1]), key)
        reject(grade, (key, rows + rows[:1]), key)
        print("rejected full export, stale attempt, changed rubric, missing and duplicate cases")


if __name__ == "__main__":
    main()
