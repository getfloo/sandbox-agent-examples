"""Fixed local snippets, never a general-purpose code evaluator."""
import hashlib
from pathlib import Path
import platform
import subprocess
import tempfile

CASES = {
    "Python": ["python3", "-I", "-c", "import sys; print(sum(map(int, sys.stdin)))"],
    "Node.js": ["node", "-e", r"""
const rows = require('node:fs').readFileSync(0, 'utf8').trim().split('\n');
console.log(rows.map(Number).reduce((a, b) => a + b, 0));
"""],
    "R": ["Rscript", "--vanilla", "-e", r'cat(sum(scan("stdin", integer(), quiet=TRUE)), "\n", sep="")'],
}


def version(exe):
    p = subprocess.run([exe, "--version"], capture_output=True, check=True, timeout=10)
    return (p.stdout + p.stderr).decode().strip()


def check(command, payload=b"13\n-5\n34\n", expected=b"42\n"):
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run(command, input=payload, cwd=work,
                                capture_output=True, timeout=10)
    if result.returncode:
        raise ValueError("exit")
    if result.stdout != expected:
        raise ValueError("bytes")
    return result.stdout


def request(attempt, language, payload):
    command = CASES[language]
    return (attempt, language, version(command[0]), tuple(command), hashlib.sha256(payload).digest())


def run_once(root, attempt, language, payload, *, lose_ack=False):
    # The caller allocates these fixed attempt names. Keep receipts outside the guest.
    identity = request(attempt, language, payload)
    folder = root / attempt
    folder.mkdir()
    output = folder / "result"
    result = check(CASES[language], payload)
    output.write_bytes(result)
    if lose_ack:
        return None
    return identity, hashlib.sha256(result).digest()


def accepts(receipt, wanted, output):
    return (receipt is not None and output.parent.name == wanted[0]
            and receipt == (wanted, hashlib.sha256(output.read_bytes()).digest()))


def retry():
    original = b"13\n-5\n34\n"
    edited = b"14\n-6\n34\n"
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        lost = run_once(root, "one", "Python", original, lose_ack=True)
        old = root / "one" / "result"
        if old.read_bytes() != b"42\n" or accepts(lost, request("one", "Python", original), old):
            raise AssertionError("output alone cannot confirm completion")
        receipt = run_once(root, "two", "Node.js", original)
        path = root / "two" / "result"
        wanted = request("two", "Node.js", original)
        if not accepts(receipt, wanted, path):
            raise AssertionError("fresh Node.js result missing")
        if accepts(receipt, wanted, old):
            raise AssertionError("accepted a different attempt’s file")
        check(CASES["Node.js"], edited)  # Same answer, different input.
        for other in (request("three", "Node.js", original),
                      request("two", "R", original),
                      request("two", "Node.js", edited),
                      (*wanted[:2], "other version", *wanted[3:])):
            if accepts(receipt, other, path):
                raise AssertionError("accepted stale receipt")
        path.write_bytes(b"43\n")
        if accepts(receipt, wanted, path):
            raise AssertionError("accepted replaced output")
    print("retry: rejected missing receipt, attempt, interpreter, input, version and output changes")


if __name__ == "__main__":
    print("Local Linux image:", platform.machine())
    for name, program in CASES.items():
        print(version(program[0]))
        check(program)
        print(f"{name}: 42")
    # Reuse one approved input, even if a writer replaces the file between calls.
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder, "input.txt")
        source.write_bytes(b"13\n-5\n34\n")
        approved = hashlib.sha256(source.read_bytes()).digest()
        snapshot = source.read_bytes()
        if hashlib.sha256(snapshot).digest() != approved:
            raise ValueError("revision changed")
        check(CASES["Python"], snapshot)
        source.write_bytes(b"13\n-5\n35\n")
        check(CASES["Node.js"], snapshot)
        check(CASES["R"], snapshot)
        if hashlib.sha256(source.read_bytes()).digest() == approved:
            raise AssertionError("missed edit")
        check(CASES["R"], source.read_bytes(), b"43\n")
    print("approved revision: 42 in all three, changed input: 43")
    for code, expected in (("print(41)", "bytes"), ("print(42); raise SystemExit(7)", "exit")):
        try:
            check(["python3", "-I", "-c", code])
        except ValueError as error:
            if str(error) != expected:
                raise
        else:
            raise AssertionError("accepted a bad result")
    print("rejected wrong output and nonzero exit")
    retry()
