"""Offline, one local review queue. Inputs and test runner are trusted."""
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from contextlib import closing
from pathlib import Path

SUITE = Path(__file__).with_name("suite.py").read_bytes()
EXPECTED = ("Shipping.test_above", "Shipping.test_below", "Shipping.test_cutoff")
ACTION = "queue-review"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(root, attempt, mode):
    folder = root / attempt
    folder.mkdir()
    (folder / "suite.py").write_bytes(SUITE)
    exit_code = subprocess.run([sys.executable, "-I", "suite.py", mode],
                               cwd=folder, timeout=10).returncode
    report = (folder / "report.xml").read_bytes()
    manifest = dict(attempt=attempt, revision=sha(SUITE), expected=list(EXPECTED),
                    report_sha256=sha(report), exit_code=exit_code, mode=mode)
    with (root / (attempt + ".json")).open("x") as out:
        json.dump(manifest, out, sort_keys=True)
    return manifest


def checked(root, attempt):
    # Resolve only controller-owned fixture IDs. Read the report once.
    if attempt not in {"partial", "skip", "retry"}:
        return None
    try:
        manifest = json.loads((root / (attempt + ".json")).read_bytes())
        report = (root / attempt / "report.xml").read_bytes()
        suite = (root / attempt / "suite.py").read_bytes()
        xml = ET.fromstring(report)
    except (OSError, ValueError, ET.ParseError):
        return None
    if not isinstance(manifest, dict) or suite != SUITE:
        return None
    cases = []
    for case in xml:
        if case.tag != "testcase" or len(case) or set(case.attrib) != {"classname", "name"}:
            return None
        cases.append(case.get("classname") + "." + case.get("name"))
    if (xml.tag != "testsuite" or xml.attrib != {"name": "shipping", "tests": "3"}
            or sorted(cases) != list(EXPECTED)):
        return None
    expected = dict(attempt=attempt, revision=sha(SUITE), expected=list(EXPECTED),
                    report_sha256=sha(report), exit_code=0, mode="all")
    if manifest != expected:
        return None
    return sha(json.dumps(expected, sort_keys=True).encode())


def open_queue(root):
    db = sqlite3.connect(root / "queue.db")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS approval (job TEXT PRIMARY KEY, proof TEXT, action TEXT);
        CREATE TABLE IF NOT EXISTS queued (job TEXT PRIMARY KEY, proof TEXT, action TEXT);
    """)
    return db


def submit(root, attempt, action):
    proof = checked(root, attempt)
    if not proof or action != ACTION:
        return "held"
    with closing(open_queue(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        grant = db.execute("SELECT proof, action FROM approval WHERE job='shipping'").fetchone()
        if grant != (proof, action):
            return "held"
        db.execute("INSERT OR IGNORE INTO queued VALUES ('shipping', ?, ?)", (proof, action))
        if db.execute("SELECT changes()").fetchone()[0]:
            return "queued"
        prior = db.execute("SELECT proof, action FROM queued WHERE job='shipping'").fetchone()
        return "already queued" if prior == grant else "conflict"


def replay(root):
    for attempt, mode in [("partial", "filtered"), ("skip", "skipped"), ("retry", "all")]:
        result = run(root, attempt, mode)
        proof = checked(root, attempt)
        if result["exit_code"] != 0 or bool(proof) != (attempt == "retry"):
            raise RuntimeError(attempt)
        print(attempt, "exit 0", "verified" if proof else "rejected")
    if submit(root, "retry", ACTION) != "held":
        raise RuntimeError("no approval")
    # Synthetic approval for only this verified receipt and local action.
    with closing(open_queue(root)) as db, db:
        db.execute("INSERT INTO approval VALUES ('shipping', ?, ?)", (proof, ACTION))
    first = submit(root, "retry", ACTION)
    # Reopen after commit as if the first acknowledgement was lost.
    second = submit(root, "retry", ACTION)
    if (first, second) != ("queued", "already queued"):
        raise RuntimeError((first, second))
    print(first, "->", second)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        replay(Path(temp))
