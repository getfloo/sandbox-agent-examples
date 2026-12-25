"""One local, synthetic morning briefing. Python 3.10+ with IANA time zones."""
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

SCHEMA = """
CREATE TABLE notes(
  reader TEXT, day TEXT, revision INTEGER, body BLOB NOT NULL,
  PRIMARY KEY(reader, day, revision)
);
CREATE TABLE due(
  reader TEXT, briefing_day TEXT, scheduled_utc TEXT, note_day TEXT,
  revision INTEGER, digest TEXT, PRIMARY KEY(reader, briefing_day)
);
CREATE TABLE reports(
  reader TEXT, briefing_day TEXT, revision INTEGER, digest TEXT, body TEXT,
  PRIMARY KEY(reader, briefing_day)
);
"""


def checkpoint(db, reader, scheduled, zone, revision, approved_digest):
    """The app records the approved version before the job starts."""
    if scheduled.utcoffset() != timedelta(0):
        raise ValueError("expected UTC")
    day = scheduled.astimezone(ZoneInfo(zone)).date()
    prior = day - timedelta(days=1)
    db.execute("INSERT INTO due VALUES (?, ?, ?, ?, ?, ?)",
               (reader, day.isoformat(), scheduled.isoformat(), prior.isoformat(),
                revision, approved_digest))
    return reader, day.isoformat()


def process(db, reader, day, now):
    from hashlib import sha256

    if now.utcoffset() != timedelta(0):
        raise ValueError("expected UTC")
    with db:
        db.execute("BEGIN IMMEDIATE")
        key = (reader, day)
        if db.execute("SELECT 1 FROM reports WHERE reader=? AND briefing_day=?", key).fetchone():
            return "already saved"
        slot = db.execute("SELECT scheduled_utc, note_day, revision, digest FROM due "
                          "WHERE reader=? AND briefing_day=?", key).fetchone()
        if slot is None:
            return "unknown slot"
        scheduled, prior, revision, expected = slot
        if now < datetime.fromisoformat(scheduled):
            return "too early"
        row = db.execute("SELECT body FROM notes WHERE reader=? AND day=? AND revision=?",
                         (reader, prior, revision)).fetchone()
        if row is None or sha256(row[0]).hexdigest() != expected:
            return "check notes"
        # Stand-in for a short deterministic summary. No external calls under this lock.
        try:
            text = row[0].decode().strip()
        except UnicodeDecodeError:
            return "check notes"
        if not text:
            return "check notes"
        title = text.splitlines()[0]
        db.execute("INSERT INTO reports VALUES (?, ?, ?, ?, ?)",
                   (*key, revision, expected, f"{day} from {prior}: {title}"))
        return "saved"


if __name__ == "__main__":
    path, reader_id, briefing_day, attempt_utc = sys.argv[1:]
    with closing(sqlite3.connect(path)) as connection:
        print(process(connection, reader_id, briefing_day, datetime.fromisoformat(attempt_utc)))
