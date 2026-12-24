"""Two local workers share a single permit for editor reads. The supervisor survives."""
from contextlib import closing
from hashlib import sha256
from multiprocessing import get_context
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from editor import SAVED, bridge, fetch, language_server, require


def revision(source):
    return sha256(source.read_bytes()).hexdigest()


def setup(db):
    with closing(sqlite3.connect(db)) as con:
        con.executescript("""
            CREATE TABLE slot (id INTEGER PRIMARY KEY CHECK(id=1), generation INTEGER, job TEXT);
            INSERT INTO slot VALUES(1,0,NULL);
            CREATE TABLE checkpoint (job TEXT PRIMARY KEY, revision TEXT, symbol TEXT);
            CREATE TABLE receipt (job TEXT PRIMARY KEY, revision TEXT, symbol TEXT);
        """)


def claim(db, job):
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        changed = con.execute("""
            UPDATE slot SET generation=generation+1,job=?
            WHERE job IS NULL AND NOT EXISTS(SELECT 1 FROM receipt WHERE job=?)
        """, (job, job)).rowcount
        if changed:
            return con.execute("SELECT generation FROM slot").fetchone()[0]


def release(db, job, token):
    with closing(sqlite3.connect(db)) as con, con:
        return con.execute("UPDATE slot SET job=NULL WHERE job=? AND generation=?",
                           (job, token)).rowcount


def record(db, job, token, rev, symbol, final=False):
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        if not con.execute("SELECT 1 FROM slot WHERE job=? AND generation=?",
                           (job, token)).fetchone():
            return False
        if final:
            con.execute("INSERT INTO receipt VALUES(?,?,?)", (job, rev, symbol))
            con.execute("UPDATE slot SET job=NULL")
        else:
            con.execute("INSERT INTO checkpoint VALUES(?,?,?)", (job, rev, symbol))
        return True


def recover(db, job, token, source):
    rev = revision(source)
    with closing(sqlite3.connect(db)) as con:
        row = con.execute("SELECT revision,symbol FROM checkpoint WHERE job=?", (job,)).fetchone()
    # A fixed expected answer is the independent oracle for this synthetic source.
    require(row == (rev, "saved_total") and source.read_text() == SAVED, "stale checkpoint")
    require(record(db, job, token, *row, final=True), "lost ownership")


def worker(db, job, source, port, pipe):
    while True:
        op = pipe.recv()
        if op == "stop":
            return
        token = claim(db, job)
        if token is None:
            pipe.send("busy")
            continue
        if op == "resume":
            recover(db, job, token, source)
        else:
            rev = revision(source)
            pid, symbols = fetch(port)
            require(symbols == ["saved_total"] and revision(source) == rev, "unexpected input")
            require(record(db, job, token, rev, symbols[0], final=op == "finish"), "lost slot")
            if op == "interrupt":
                pipe.send((token, pid))
                require(pipe.recv() == "crash", "expected simulated crash")
                os._exit(17)  # after commit, before the job receipt
        pipe.send(token)


def ask(channel, op):
    channel.send(op)
    require(channel.poll(15), "worker timed out")
    return channel.recv()


def exercise(db, source, port, pid):
    ctx = get_context("spawn")
    children = []

    def start(job):
        parent, child = ctx.Pipe()
        process = ctx.Process(target=worker, args=(db, job, source, port, child))
        process.start()
        child.close()
        children.append((process, parent))
        return process, parent

    try:
        owner, a = start("A")
        _, b = start("B")
        old, observed = ask(a, "interrupt")
        require(observed == pid and ask(b, "finish") == "busy", "overlap")
        a.send("crash")
        owner.join(5)
        require(owner.exitcode == 17, "owner exit is uncertain")
        require(ask(b, "finish") == "busy", "slot vanished after crash")
        require(release(db, "A", old) == 1, "incorrect reclaim")
        _, replacement = start("A")
        require(ask(replacement, "resume") == 2, "restart failed")
        require(ask(b, "finish") == 3, "second job failed")
        require(ask(replacement, "resume") == "busy", "duplicate receipt")
        with closing(sqlite3.connect(db)) as con:
            rows = con.execute("SELECT * FROM receipt ORDER BY job").fetchall()
            require(rows == [(job, revision(source), "saved_total") for job in "AB"],
                    "wrong receipts")
            require(con.execute("SELECT job FROM slot").fetchone() == (None,), "slot leaked")
    finally:
        for process, channel in children:
            if process.is_alive():
                try:
                    channel.send("stop")
                except OSError:
                    pass
            process.join(3)
            if process.is_alive():
                process.kill()
                process.join()
            channel.close()
            process.close()


def replay():
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        db, source = root / "jobs.sqlite", root / "total.c"
        source.write_text(SAVED)
        setup(db)
        with language_server(source) as client, bridge(client) as port:
            exercise(db, source, port, client.process.pid)
            require(fetch(port) == [client.process.pid, ["saved_total"]], "editor replaced")
    print("PASS workers=2 slots=1 confirmed_exit=1 resumed=1 receipts=2 editor_unchanged=yes")


if __name__ == "__main__":
    replay()
