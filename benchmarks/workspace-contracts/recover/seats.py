"""Application policy for one fixed org and app. No live provider calls in the replay."""
import hashlib
import sqlite3
from contextlib import closing, contextmanager
from uuid import uuid4

SCHEMA = """
CREATE TABLE members(subject TEXT PRIMARY KEY, customer TEXT NOT NULL);
CREATE TABLE attempts(
    customer TEXT NOT NULL, request TEXT NOT NULL, name TEXT NOT NULL UNIQUE,
    phase TEXT NOT NULL, machine TEXT UNIQUE, digest TEXT,
    PRIMARY KEY(customer, request)
);
CREATE UNIQUE INDEX one_live_slot ON attempts(customer) WHERE phase != 'closed';
"""


@contextmanager
def transaction(path, subject):
    # subject comes from verified server identity. Never accept a customer from a form.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT customer FROM members WHERE subject=?", (subject,)).fetchone()
        if not row:
            raise PermissionError("unknown or revoked")
        yield db, row[0]


def reserve(path, subject, request):
    """Only the transaction that inserts a new row may dispatch a create."""
    with transaction(path, subject) as (db, customer):
        name = "ws-" + uuid4().hex
        inserted = db.execute(
            "INSERT INTO attempts(customer,request,name,phase) VALUES (?,?,?,'pending') "
            "ON CONFLICT DO NOTHING", (customer, request, name)
        )
        return name if inserted.rowcount == 1 else None


def record(path, subject, request, name, machine, digest):
    """Internal only. Use a returned object ID and the approved file digest."""
    with transaction(path, subject) as (db, customer):
        result = db.execute(
            "UPDATE attempts SET machine=?, digest=?, phase='active' "
            "WHERE customer=? AND request=? AND name=? AND phase='pending'",
            (machine, digest, customer, request, name)
        )
        if result.rowcount != 1:
            raise ValueError("stale or unmatched create")


def lookup(db, customer, request, phase):
    row = db.execute(
        "SELECT machine, digest FROM attempts WHERE customer=? AND request=? AND phase=?",
        (customer, request, phase)
    ).fetchone()
    if not row:
        raise PermissionError("no matching workspace")
    return row


def reopen(path, subject, request, from_id):
    with transaction(path, subject) as (db, customer):
        machine, digest = lookup(db, customer, request, "active")
    box = from_id(machine)
    if box.object_id != machine or box.poll() is not None:
        raise ValueError("workspace unavailable")
    data = box.filesystem.read_bytes("/work/checkpoint.txt")
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("wrong checkpoint")
    # Recheck membership and the exact binding before returning any bytes.
    with transaction(path, subject) as (db, current):
        if current != customer or lookup(db, current, request, "active") != (machine, digest):
            raise PermissionError("binding changed")
    return data


def retire(path, subject, request, from_id):
    with transaction(path, subject) as (db, customer):
        machine, _ = lookup(db, customer, request, "active")
        db.execute("UPDATE attempts SET phase='closing' WHERE machine=?", (machine,))
    box = from_id(machine)
    if box.object_id != machine:
        raise ValueError("wrong workspace")
    if box.terminate(wait=True) is None:
        raise ValueError("no termination receipt")
    confirm_closed(path, subject, request, machine)


def confirm_closed(path, subject, request, machine):
    """Internal receipt handler. A late receipt can only close its original operation."""
    with transaction(path, subject) as (db, customer):
        closed = db.execute(
            "UPDATE attempts SET phase='closed' WHERE customer=? AND request=? "
            "AND machine=? AND phase='closing'", (customer, request, machine)
        )
        if closed.rowcount != 1:
            raise ValueError("stale or unmatched termination")
