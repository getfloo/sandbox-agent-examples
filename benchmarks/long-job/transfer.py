"""Two-part local upload. Only the coordinator writes files and changes state."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4

PARTS = (b"test,status\n", b"checkout,passed\n")
REV = "commit-a/suite-1"
EXPECTED = b"".join(PARTS)


def digest(data):
    return sha256(data).hexdigest()


@contextmanager
def transaction(root):
    # Serialize this tiny demo, including file IO. Never hold this across network IO.
    db = sqlite3.connect(root / "app.db", timeout=5)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def init(root):
    with transaction(root) as db:
        db.execute("""CREATE TABLE uploads(
            slot TEXT PRIMARY KEY, revision TEXT, deadline INTEGER,
            state TEXT, version INTEGER, size INTEGER, checksum TEXT)""")
        db.execute("""CREATE TABLE receipts(
            revision TEXT PRIMARY KEY, slot TEXT, checksum TEXT)""")


def reserve(root, now):
    # One job, a trusted revision and a maximum of one replacement.
    slot = uuid4().hex
    with transaction(root) as db:
        rows = db.execute("SELECT state FROM uploads").fetchall()
        if len(rows) >= 2 or any(r[0] in ("open", "accepted") for r in rows):
            raise ValueError("no start available")
        db.execute("INSERT INTO uploads VALUES (?,?,?,'open',0,0,?)",
                   (slot, REV, now + 10, digest(b"")))
    return slot


def lookup(db, slot):
    row = db.execute("SELECT * FROM uploads WHERE slot=?", (slot,)).fetchone()
    if not row:
        raise LookupError("unknown slot")
    return row


def checked(root, row):
    path = root / row["slot"]
    data = path.read_bytes() if row["size"] or path.exists() else b""
    if (len(data), digest(data)) != (row["size"], row["checksum"]):
        raise ValueError("changed bytes")
    return data


def receive(root, slot, revision, index, data, now):
    with transaction(root) as db:
        row = lookup(db, slot)
        if row["state"] != "open" or now >= row["deadline"] or revision != row["revision"]:
            raise ValueError("closed or wrong revision")
        if not 0 <= index < len(PARTS) or index > row["version"] or data != PARTS[index]:
            raise ValueError("unexpected part")
        before = checked(root, row)
        if index < row["version"]:
            return row["version"]  # Retry after a lost acknowledgment.
        with (root / slot).open("ab") as stream:
            stream.write(data)
        db.execute("""UPDATE uploads SET version=version+1, size=?, checksum=?
                      WHERE slot=?""", (len(before + data), digest(before + data), slot))
        return index + 1


def commit(root, slot, revision, now):
    with transaction(root) as db:
        row = lookup(db, slot)
        if revision != row["revision"] or checked(root, row) != EXPECTED:
            raise ValueError("incomplete or wrong revision")
        if row["state"] == "accepted":
            return slot
        if row["state"] != "open" or now >= row["deadline"]:
            raise ValueError("closed")
        db.execute("INSERT INTO receipts VALUES(?,?,?)", (revision, slot, row["checksum"]))
        db.execute("UPDATE uploads SET state='accepted' WHERE slot=?", (slot,))
        return slot


def read(root, revision):
    with transaction(root) as db:
        receipt = db.execute("SELECT * FROM receipts WHERE revision=?", (revision,)).fetchone()
        if not receipt:
            raise LookupError("no committed output")
        row = lookup(db, receipt["slot"])
        if row["state"] != "accepted" or row["checksum"] != receipt["checksum"]:
            raise ValueError("invalid receipt")
        return checked(root, row)


def plan(root, slot):
    # A snapshot is never permission to delete.
    with transaction(root) as db:
        row = lookup(db, slot)
        return slot, row["version"], row["checksum"]


def retire(root, snapshot, now):
    slot, version, checksum = snapshot
    with transaction(root) as db:
        return db.execute("""UPDATE uploads SET state='retiring'
              WHERE slot=? AND version=? AND checksum=? AND state='open'
                AND deadline<=? AND NOT EXISTS(SELECT 1 FROM receipts WHERE slot=?)""",
              (slot, version, checksum, now, slot)).rowcount == 1


def sweep(root, slot, after_unlink=lambda: None):
    with transaction(root) as db:
        row = lookup(db, slot)
        if row["state"] != "retiring":
            return False
        path = root / row["slot"]
        if path.exists():
            checked(root, row)
            path.unlink()
            after_unlink()  # A restart can finish the tombstone if the path is gone.
        db.execute("UPDATE uploads SET state='removed' WHERE slot=?", (slot,))
        return True


def model(restart):
    # One 4 MiB object per part, retained one month. One PUT and GET per object.
    jobs = 1000
    extra = 20 if restart else 0
    vm = (jobs + extra) * (120 * 0.0525 + 5 * 0.01875) / 3600
    objects = jobs * 2 + extra
    storage = objects * (4 / 1024 * 0.0334 + (0.00835 + 0.000668) / 1000)
    return (vm + storage) / jobs


def replay():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        init(root)
        old = reserve(root, 0)
        receive(root, old, REV, 0, PARTS[0], 1)
        if not retire(root, plan(root, old), 10):
            raise AssertionError("expired partial was not fenced")
        new = reserve(root, 10)
        receive(root, new, REV, 0, PARTS[0], 11)
        candidate = plan(root, new)
        receive(root, new, REV, 1, PARTS[1], 12)
        commit(root, new, REV, 13)
        if retire(root, candidate, 20) or not sweep(root, old):
            raise AssertionError("cleanup chose the wrong slot")
        if (root / old).exists() or read(root, REV) != EXPECTED:
            raise AssertionError("invalid report")
        print("PASS 1 partial removed, 1 accepted report", digest(EXPECTED))


if __name__ == "__main__":
    replay()
    print(f"modeled credits per report: resume {model(False):.8f}, restart {model(True):.8f}")
