"""Offline file publication race. The app owns both directories and the database."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
from uuid import uuid4

SCOPE = ("customer-a", "exceptions", "input-v1")
OLD = b"id,difference\n17,99\n"
WINNER = b"id,difference\n17,11\n"


def digest(data):
    return sha256(data).hexdigest()


@dataclass(frozen=True)
class Attempt:
    # Trusted app state, never reconstructed from a worker's request body.
    scope: tuple
    epoch: int
    slot: Path


def connect(root):
    return sqlite3.connect(root / "jobs.sqlite", timeout=5)


def start(root):
    (root / "stage").mkdir()
    (root / "private").mkdir()
    with connect(root) as db:
        db.execute("""CREATE TABLE jobs (
            customer TEXT, job TEXT, revision TEXT, epoch INTEGER, slot TEXT,
            expires INTEGER, object_key TEXT, nbytes INTEGER, checksum TEXT,
            PRIMARY KEY(customer,job,revision))""")
        slot = uuid4().hex
        db.execute("INSERT INTO jobs VALUES(?,?,?,1,?,10,NULL,NULL,NULL)",
                   (*SCOPE, slot))
    return Attempt(SCOPE, 1, root / "stage" / slot)


WHERE = "customer=? AND job=? AND revision=? AND epoch=? AND slot=?"


def identity(attempt):
    return (*attempt.scope, attempt.epoch, attempt.slot.name)


def reclaim(root, old, tick):
    slot = uuid4().hex
    with connect(root) as db:
        changed = db.execute(f"""UPDATE jobs SET epoch=epoch+1, slot=?, expires=?
            WHERE {WHERE} AND expires<=? AND object_key IS NULL""",
            (slot, tick + 10, *identity(old), tick)).rowcount
        if changed != 1:
            raise ValueError("cannot reclaim")
    return Attempt(old.scope, old.epoch + 1, root / "stage" / slot)


def upload(attempt, data):
    # Simulate the app accepting bytes for this attempt, never a requested path.
    attempt.slot.write_bytes(data)


def publish(root, attempt, expected, clock, after_copy=lambda: None):
    # The grader supplies expected from the bytes it approved, independently of uploads.
    data = attempt.slot.read_bytes()
    if digest(data) != expected:
        raise ValueError("unapproved bytes")
    key = uuid4().hex
    with (root / "private" / key).open("xb") as out:
        out.write(data)
    after_copy()  # A takeover or a crash can happen before the database write.
    with connect(root) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(f"""UPDATE jobs SET object_key=?, nbytes=?, checksum=?
            WHERE {WHERE} AND expires>? AND object_key IS NULL""",
            (key, len(data), expected, *identity(attempt), clock()))
        row = db.execute(f"""SELECT object_key,nbytes,checksum FROM jobs
            WHERE {WHERE}""", identity(attempt)).fetchone()
        if not row or row[0] is None:
            raise ValueError("lost ownership")
        if row[1:] != (len(data), expected):
            raise ValueError("conflicting receipt")
    # The same accepted digest returns the first key, even after a lost reply.
    return row[0]


def download(root, scope):
    with connect(root) as db:
        row = db.execute("""SELECT object_key,nbytes,checksum FROM jobs
            WHERE customer=? AND job=? AND revision=?""", scope).fetchone()
    if not row or row[0] is None:
        raise LookupError("no receipt")
    data = (root / "private" / row[0]).read_bytes()
    if (len(data), digest(data)) != row[1:]:
        raise ValueError("damaged file")
    return data


def replay(copy_first):
    with TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool:
        root = Path(tmp)
        old = start(root)
        waiting, released = Event(), Event()
        tick = 1

        def pause():
            waiting.set()
            if not released.wait(5):
                raise TimeoutError("replacement stalled")

        def late():
            if not copy_first:
                pause()
            upload(old, OLD)
            try:
                publish(root, old, digest(OLD), lambda: tick, pause if copy_first else lambda: None)
            except ValueError as error:
                if str(error) == "lost ownership":
                    return
                raise
            raise AssertionError("accepted stale file")

        stale = pool.submit(late)
        try:
            if not waiting.wait(5):
                raise TimeoutError("first attempt stalled")
            tick = 10
            new = reclaim(root, old, tick)
            upload(new, WINNER)
            key = publish(root, new, digest(WINNER), lambda: tick)
        finally:
            released.set()
        stale.result()
        if download(root, SCOPE) != WINNER or (root / "private" / key).read_bytes() != WINNER:
            raise AssertionError("accepted bytes changed")
        return digest(WINNER)


def model(copies):
    # 110 attempts, 100 successes. One PUT, one GET per retained object.
    vm = 110 * (60 * 0.0525 + 5 * 0.01875) / 3600
    storage = copies * 10 / 1024 * 0.0334
    requests = copies * (0.00835 + 0.000668) / 1000
    return (vm + storage + requests) / 100


if __name__ == "__main__":
    for first in (False, True):
        print("late commit" if first else "late upload", replay(first))
    print("PASS 2 races, replacement CSV intact")
    for count in (210, 220):
        print(f"{count} objects: {model(count):.8f} modeled credits per accepted report")
