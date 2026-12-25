"""Fixed local snippets, never a general-purpose code evaluator."""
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


def check(command):
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run(command, input=b"13\n-5\n34\n", cwd=work,
                                capture_output=True, timeout=10)
    if result.returncode:
        raise ValueError("exit")
    if result.stdout != b"42\n":
        raise ValueError("bytes")


if __name__ == "__main__":
    for name, program in CASES.items():
        check(program)
        print(f"{name}: 42")
    for code, expected in (("print(41)", "bytes"), ("print(42); raise SystemExit(7)", "exit")):
        try:
            check(["python3", "-I", "-c", code])
        except ValueError as error:
            if str(error) != expected:
                raise
        else:
            raise AssertionError("accepted a bad result")
    print("rejected wrong output and nonzero exit")
