"""One build per approved input. Local SQLite controller and synthetic image store."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
from time import sleep
from uuid import uuid4

from cache_race import compute

MAX_LEASES = 2
LEASE_TICKS = 10
SOURCE = b"6 * 7\n"
PAYLOAD = b'{"answer":42}\n'


@dataclass(frozen=True)
class Approval:
    org: str = "demo"
    revision: str = "rev7"
    inputs: str = sha256(SOURCE).hexdigest()
    lock: str = sha256(b"dependencies v3").hexdigest()
    runtime: str = "python-3.12-linux"
    expected: str = sha256(PAYLOAD).hexdigest()

    @property
    def key(self):
        return sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Lease:
    key: str
    owner: str
    epoch: int


@dataclass(frozen=True)
class Receipt:
    lease: Lease
    image: str


@contextmanager
def transaction(root, write=True):
    with closing(sqlite3.connect(root / "jobs.db", timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def start(root):
    with transaction(root) as db:
        db.execute("""CREATE TABLE jobs (
            key TEXT PRIMARY KEY, owner TEXT, epoch INTEGER, expires INTEGER,
            stage TEXT, workspace TEXT UNIQUE, image TEXT UNIQUE, cleaned INTEGER DEFAULT 0,
            creator TEXT, creator_epoch INTEGER
        )""")


def row(db, key):
    return db.execute("SELECT * FROM jobs WHERE key=?", (key,)).fetchone()


def claim(root, approval, owner, now):
    """Trusted coordinator supplies time. Only known-safe stages permit takeover."""
    key = approval.key
    with transaction(root) as db:
        job = row(db, key)
        if job is None:
            db.execute("""INSERT INTO jobs(key,owner,epoch,expires,stage)
                          VALUES(?,?,1,?,'reserved')""", (key, owner, now + LEASE_TICKS))
            return Lease(key, owner, 1)
        if (job["stage"] not in ("reserved", "built") or now < job["expires"]
                or job["epoch"] >= MAX_LEASES):
            return None
        db.execute("UPDATE jobs SET owner=?, epoch=epoch+1, expires=? WHERE key=?",
                   (owner, now + LEASE_TICKS, key))
        return Lease(key, owner, job["epoch"] + 1)


def require(db, lease, stage, now=None):
    job = row(db, lease.key)
    if (not job or (job["owner"], job["epoch"], job["stage"]) !=
            (lease.owner, lease.epoch, stage)):
        raise ValueError("wrong owner, epoch or stage")
    if now is not None and now >= job["expires"]:
        raise ValueError("expired")
    return job


def dispatch(root, lease, now):
    # Commit the intent before starting work. A crash in this gap also blocks a retry.
    with transaction(root) as db:
        require(db, lease, "reserved", now)
        db.execute("UPDATE jobs SET stage='building', creator=?, creator_epoch=? WHERE key=?",
                   (lease.owner, lease.epoch, lease.key))


def finish_build(root, lease, approval):
    # A tiny local task. Exclusive creation detects any duplicate start.
    if lease.key != approval.key:
        raise ValueError("wrong input")
    if sha256(SOURCE).hexdigest() != approval.inputs:
        raise ValueError("input digest mismatch")
    with transaction(root, False) as db:
        require(db, lease, "building")
    workspace = "sb-" + lease.key
    with (root / workspace).open("xb") as out:
        out.write(json.dumps({"answer": 6 * 7}, separators=(",", ":")).encode() + b"\n")
    verify(root, workspace, approval)
    with transaction(root) as db:
        require(db, lease, "building")
        db.execute("UPDATE jobs SET stage='built', workspace=? WHERE key=?", (workspace, lease.key))


def verify(root, resource, approval):
    data = (root / resource).read_bytes()
    if sha256(data).hexdigest() != approval.expected:
        raise ValueError("wrong bytes")
    return data


def snapshot(root, lease, approval, now, *, lose_reply=False):
    if lease.key != approval.key:
        raise ValueError("wrong input")
    with transaction(root) as db:
        job = require(db, lease, "built", now)
        data = verify(root, job["workspace"], approval)
        db.execute("UPDATE jobs SET stage='sending' WHERE key=?", (lease.key,))
    # The stand-in saves bytes outside the transaction. No caller can infer its ID.
    image = "im-" + uuid4().hex
    with (root / image).open("xb") as out:
        out.write(data)
    if lose_reply:
        raise TimeoutError("lost image ID")
    return Receipt(lease, image)


def confirm(root, lease, approval, receipt):
    """Only the trusted receiver of this request's reply calls confirm."""
    if receipt.lease != lease:
        raise ValueError("wrong attempt")
    image = receipt.image
    if lease.key != approval.key or not image.startswith("im-") or Path(image).name != image:
        raise ValueError("wrong receipt")
    verify(root, image, approval)
    with transaction(root) as db:
        require(db, lease, "sending")
        db.execute("UPDATE jobs SET stage='ready', image=? WHERE key=?", (image, lease.key))


def read(root, approval):
    with transaction(root, False) as db:
        job = row(db, approval.key)
    if not job or job["stage"] != "ready":
        return None
    verify(root, job["image"], approval)
    return job["image"]


def wait_for(root, approval, pause=sleep):
    """Three reads at most. Timing out never grants permission to start work."""
    for delay in (0, 1, 2):
        if delay:
            pause(delay)
        image = read(root, approval)
        if image is not None:
            return image
    raise TimeoutError("no verified receipt")


def cleanup(root, lease, approval):
    # No caller-provided path. Only this job's disposable workspace can be removed.
    if lease.key != approval.key:
        raise ValueError("wrong input")
    with transaction(root) as db:
        job = row(db, lease.key)
        if not job or job["stage"] != "ready":
            raise ValueError("unresolved")
        if (job["creator"], job["creator_epoch"]) != (lease.owner, lease.epoch):
            raise ValueError("wrong creator")
        if not job["cleaned"]:
            verify(root, job["image"], approval)
            (root / job["workspace"]).unlink(missing_ok=True)
            db.execute("UPDATE jobs SET cleaned=1 WHERE key=?", (lease.key,))


def contenders(root, approval, n, now):
    barrier = Barrier(n, timeout=10)

    def enter(i):
        barrier.wait()
        return claim(root, approval, str(i), now)

    with ThreadPoolExecutor(max_workers=n) as pool:
        return [ticket for ticket in pool.map(enter, range(n)) if ticket]


def separate(root, approval, n):
    # Same approved input, independent caches, no cross-caller reuse.
    def run(i):
        folder = root / f"control-{i}"
        folder.mkdir()
        start(folder)
        lease = claim(folder, approval, str(i), 0)
        dispatch(folder, lease, 1)
        finish_build(folder, lease, approval)
        receipt = snapshot(folder, lease, approval, 2)
        confirm(folder, lease, approval, receipt)
        image = wait_for(folder, approval)
        cleanup(folder, lease, approval)
        return image

    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(run, range(n)))


def replay(root):
    start(root)
    approval = Approval()
    leader, = contenders(root, approval, 12, 0)
    dispatch(root, leader, 1)
    finish_build(root, leader, approval)
    receipt = snapshot(root, leader, approval, 2)
    confirm(root, leader, approval, receipt)
    with ThreadPoolExecutor(max_workers=12) as pool:
        ids = list(pool.map(lambda _: wait_for(root, approval), range(12)))
    assert ids == [receipt.image] * 12
    assert len(list(root.glob("sb-*"))) == len(list(root.glob("im-*"))) == 1
    cleanup(root, leader, approval)
    print("callers=12 builds=1 snapshots=1 verified=12")

    control = separate(root, approval, 12)
    assert len(set(control)) == 12
    assert len(list(root.glob("control-*/im-*"))) == 12
    print("separate callers=12 builds=12 snapshots=12 verified=12")

    other = Approval(revision="rev8")
    first = claim(root, other, "first", 0)
    dispatch(root, first, 1)
    finish_build(root, first, other)
    try:
        snapshot(root, first, other, 2, lose_reply=True)
    except TimeoutError:
        pass
    extra = contenders(root, other, 12, 11)
    assert not extra
    assert read(root, other) is None
    assert len(list(root.glob("im-*"))) == 2
    print("lost_reply=unresolved extra_starts=0 cleanup=held")
    print(f"modeled_credits shared={compute(1, 12):.5f} separate={compute(12, 12):.5f}")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        replay(Path(folder))
