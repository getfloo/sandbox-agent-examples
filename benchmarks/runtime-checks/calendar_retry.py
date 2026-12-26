"""Exercise a repeated London hour and lose a reply after a local SQLite commit."""
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from local_input import resolve

# One process per attempt. Request time comes from the caller, never the system clock.
CHILD = """
from datetime import datetime
import sqlite3, sys, time
time.tzset()
key, payload, mode = sys.argv[1:]
wall = time.strftime("%Y-%m-%d %H:%M %z", time.localtime(datetime.fromisoformat(key).timestamp()))
with sqlite3.connect("jobs.db") as db:
    row = db.execute("INSERT INTO jobs VALUES ('lesson', ?, ?, ?) "
                     "ON CONFLICT(calendar, instant) DO NOTHING",
                     (key, payload, wall))
    previous, = db.execute("SELECT payload FROM jobs WHERE calendar='lesson' AND instant=?",
                           (key,)).fetchone()
    if previous != payload:
        sys.exit(65)
if mode == 'lose':
    sys.exit(75)
print('new' if row.rowcount else 'replay', wall)
"""


def run(db, key, payload, zone, mode="normal", status=0):
    reply = subprocess.run([sys.executable, "-IB", "-c", CHILD, key, payload, mode],
                           env={"TZ": zone, "PATH": os.defpath}, cwd=db.parent,
                           text=True, capture_output=True, timeout=10)
    if reply.returncode != status or (status and reply.stdout):
        raise AssertionError(reply)
    return reply.stdout.strip()


def replay():
    before = os.environ.get("TZ")
    wall = datetime(2026, 10, 25, 1, 30)
    first, second = (resolve(wall, offset).isoformat() for offset in ("+0100", "+0000"))
    london = "Europe/London"
    with TemporaryDirectory() as tmp:
        db = Path(tmp, "jobs.db")
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("CREATE TABLE jobs(calendar TEXT, instant TEXT, payload TEXT, "
                         "local_label TEXT, PRIMARY KEY(calendar, instant))")
        run(db, first, "alpha", london, mode="lose", status=75)
        results = [
            run(db, second, "beta", london),
            run(db, first, "alpha", "UTC"),
            run(db, second, "beta", london),
        ]
        if results != ["new 2026-10-25 01:30 +0000", "replay 2026-10-25 00:30 +0000",
                       "replay 2026-10-25 01:30 +0000"]:
            raise AssertionError(results)
        run(db, first, "changed", london, status=65)
        with closing(sqlite3.connect(db)) as conn:
            rows = conn.execute("SELECT instant, payload, local_label FROM jobs ORDER BY instant").fetchall()
        if rows != [
            ("2026-10-25T00:30:00+00:00", "alpha", "2026-10-25 01:30 +0100"),
            ("2026-10-25T01:30:00+00:00", "beta", "2026-10-25 01:30 +0000"),
        ] or os.environ.get("TZ") != before:
            raise AssertionError(rows)
        print("2 London occurrences, 1 lost reply, 2 retries, 1 conflicting payload rejected")
        print("2 committed rows, UTC retry kept original London label, parent TZ unchanged")


if __name__ == "__main__":
    replay()
