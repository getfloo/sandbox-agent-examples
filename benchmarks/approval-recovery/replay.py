"""Two local stores and a trusted coordinator. No real destination or credentials."""
import hashlib
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from reconcile import reconcile

LEFT = 'id,cents\nA,1500\nB,400\nC,0\n'
RIGHT = 'id,cents\nD,-25\nB,401\nA,1500\n'
EXPECTED = ('id,issue,left_cents,right_cents\n'
            'B,mismatch,400,401\nC,missing_right,0,\nD,missing_left,,-25\n')
JOB = ('north', 'week-7')
# The coordinator derives these grants from a trusted identity in a real app.
GRANTS = {'reviewer': ('north', 'approve'), 'dispatcher': ('north', 'deliver'),
          'other': ('south', 'deliver'), 'analyst': ('north', 'prepare')}


def digest(report):
    return hashlib.sha256(report.encode()).hexdigest()


def require(actor, owner, action):
    if GRANTS.get(actor) != (owner, action):
        raise PermissionError(action)


def permission(db, actor, job, enabled):
    """Trusted fixture setup. Keep this operation outside the agent's tools."""
    with db:
        if enabled:
            db.execute("INSERT OR IGNORE INTO access VALUES(?,?,?)", (actor, *job))
        else:
            db.execute("DELETE FROM access WHERE actor=? AND owner=? AND job=?", (actor, *job))


def prepare(db, actor, job, report):
    require(actor, job[0], 'prepare')
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS access (
            actor TEXT, owner TEXT, job TEXT, PRIMARY KEY(actor,owner,job))""")
        db.execute("""CREATE TABLE IF NOT EXISTS reports (
            owner TEXT, job TEXT, revision INTEGER, payload TEXT,
            approved TEXT, done INTEGER, PRIMARY KEY(owner,job))""")
        db.execute("""INSERT INTO reports VALUES(?,?,1,?,NULL,0)
            ON CONFLICT(owner,job) DO UPDATE SET revision=revision+1,
            payload=excluded.payload,approved=NULL,done=0""", (*job, report))


def approve(db, actor, job, revision, checksum):
    require(actor, job[0], 'approve')
    with db:
        changed = db.execute("""UPDATE reports SET approved = ?
            WHERE owner=? AND job=? AND revision=? AND payload=?""",
            (checksum, *job, revision, read_checked(db, job, checksum)))
        if changed.rowcount != 1:
            raise ValueError('stale revision')


def read_checked(db, job, checksum):
    row = db.execute('SELECT payload FROM reports WHERE owner=? AND job=?', job).fetchone()
    if row is None or digest(row[0]) != checksum:
        raise ValueError('changed report')
    return row[0]


def deliver(db, target, actor, job, revision, interrupt=False):
    require(actor, job[0], 'deliver')
    with db:
        db.execute('BEGIN IMMEDIATE')
        allowed = db.execute("SELECT 1 FROM access WHERE actor=? AND owner=? AND job=?",
                             (actor, *job)).fetchone()
        if not allowed:
            raise PermissionError('dispatch grant required')
        row = db.execute("""SELECT approved,done FROM reports
            WHERE owner=? AND job=? AND revision=?""", (*job, revision)).fetchone()
        if row is None or not row[0]:
            raise ValueError('approval required')
        report = read_checked(db, job, row[0])
        if row[1]:
            return 'complete'
        with target:
            target.execute("""CREATE TABLE IF NOT EXISTS receipts (
                owner TEXT, job TEXT, revision INTEGER, payload TEXT,
                PRIMARY KEY(owner,job,revision))""")
            key = (*job, revision)
            prior = target.execute("""SELECT payload FROM receipts
                WHERE owner=? AND job=? AND revision=?""", key).fetchone()
            if prior is None:
                target.execute('INSERT INTO receipts VALUES(?,?,?,?)', (*key, report))
            elif prior[0] != report:
                raise ValueError('conflicting receipt')
        if interrupt:
            raise SystemExit(75)
        db.execute('UPDATE reports SET done=1 WHERE owner=? AND job=? AND revision=?', key)
    return 'reconciled' if prior else 'delivered'


def replay():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        report = reconcile(LEFT, RIGHT)
        if report != EXPECTED:
            raise AssertionError('unexpected exceptions')
        with sqlite3.connect(root / 'app.db') as db:
            prepare(db, 'analyst', JOB, report)
            permission(db, 'dispatcher', JOB, True)
            approve(db, 'reviewer', JOB, 1, digest(report))
        db.close()
        for mode, code in [('interrupt', 75), ('retry', 0), ('done', 0)]:
            with TemporaryDirectory() as worker:
                run = subprocess.run([sys.executable, str(Path(__file__).resolve()), mode, tmp],
                                     cwd=worker, timeout=10, capture_output=True, text=True)
            if run.returncode != code:
                raise RuntimeError((mode, run.returncode, run.stderr))
            if code == 0:
                print(run.stdout.strip())
        print('PASS: 3 exceptions, 1 receipt, 0 duplicate deliveries')


def worker(mode, root):
    db = sqlite3.connect(root / 'app.db')
    target = sqlite3.connect(root / 'destination.db')
    try:
        if mode != 'interrupt':
            done = db.execute('SELECT done FROM reports').fetchall()
            if done != [(int(mode == 'done'),)]:
                raise AssertionError('wrong local checkpoint')
        outcome = deliver(db, target, 'dispatcher', JOB, 1, mode == 'interrupt')
        if outcome != {'retry': 'reconciled', 'done': 'complete'}[mode]:
            raise AssertionError(outcome)
        if target.execute('SELECT * FROM receipts').fetchall() != [(*JOB, 1, EXPECTED)]:
            raise AssertionError('wrong receipt')
        print(outcome)
    finally:
        db.close()
        target.close()


if __name__ == '__main__':
    if len(sys.argv) == 1:
        replay()
    else:
        worker(sys.argv[1], Path(sys.argv[2]))
