"""Caller-owned Deep Agents workload. Importing this module starts no sandbox."""

from langchain_floo_sandbox import FlooSandbox

SCRIPT = b"""from pathlib import Path
root = Path(__file__).parent
amounts = (root / "amounts.txt").read_text().splitlines()
(root / "total.txt").write_text(str(sum(map(int, amounts))))
"""


def verify_report(sandbox):
    backend = FlooSandbox(sandbox=sandbox)
    files = [("/work/amounts.txt", b"125\n275\n"), ("/work/total.py", SCRIPT)]
    for sent, result in zip(files, backend.upload_files(files), strict=True):
        if result.error or result.path != sent[0]:
            raise RuntimeError("Upload failed")

    command = backend.execute("python3 -I /work/total.py", timeout=30)
    if command.exit_code != 0:
        raise RuntimeError(f"Exit {command.exit_code}")

    result, = backend.download_files(["/work/total.txt"])
    if result.error or result.content != b"400":
        raise RuntimeError("Missing or incorrect report")
    return result.content
