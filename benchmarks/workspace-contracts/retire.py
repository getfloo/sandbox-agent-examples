"""Application inventory check. Assumes trustworthy external build and owner records."""
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import sqlite3
from tempfile import TemporaryDirectory
import unittest


@dataclass(frozen=True)
class Copy:
    machine: str
    image: str
    state: str


def ready(generation, approved_image, allocated, inventory, candidate, receipt):
    # Each allocation is an immutable ID -> expected image mapping. Reject incomplete
    # inventories even if the first record happens to be the requested replacement.
    rows = {row.machine: row for row in inventory}
    if not allocated or len(rows) != len(inventory) or rows.keys() != allocated.keys():
        return False
    for machine, row in rows.items():
        if allocated[machine] != row.image:
            return False
        if row.image != approved_image and row.state != "terminated":
            return False
    return (candidate in rows and rows[candidate] == Copy(candidate, approved_image, "ready")
            and receipt == (generation, candidate, approved_image, "approved"))


class Rotation(unittest.TestCase):
    old = Copy("prior", "base-v1", "terminated")
    new = Copy("replacement", "base-v2", "ready")
    receipt = (2, "replacement", "base-v2", "approved")

    def check(self, rows, receipt):
        return ready(2, "base-v2", {"prior": "base-v1", "replacement": "base-v2"},
                     rows, "replacement", receipt)

    def test_complete(self):
        self.assertTrue(self.check([self.old, self.new], self.receipt))

    def test_unconfirmed(self):
        for state in ["paused", "warm", "unknown", "termination-requested"]:
            self.assertFalse(self.check([replace(self.old, state=state), self.new], self.receipt))

    def test_unaccounted(self):
        for rows in [[self.new], [self.old, self.old, self.new],
                     [self.old, self.new, Copy("extra", "base-v1", "warm")]]:
            self.assertFalse(self.check(rows, self.receipt))

    def test_stale_receipt(self):
        for receipt in (None, (1, "replacement", "base-v2", "approved"),
                        (2, "prior", "base-v2", "approved"),
                        (2, "replacement", "base-v2", "rejected")):
            self.assertFalse(self.check([self.old, self.new], receipt))

    def test_old_image(self):
        self.assertFalse(self.check([self.old, replace(self.new, image="base-v1")], self.receipt))


def eligible(db, receipt):
    """Use the current policy and account for creates that have no machine ID yet."""
    if not receipt or len(receipt) != 4 or db.execute("SELECT 1 FROM pending").fetchone():
        return False
    generation, image = db.execute("SELECT generation, image FROM policy WHERE id=1").fetchone()
    allocations = dict(db.execute("SELECT machine, image FROM allocated"))
    rows = [Copy(*row) for row in db.execute("SELECT machine, image, state FROM inventory")]
    return ready(generation, image, allocations, rows, receipt[1], receipt)


def admit(db, task, receipt):
    # Every writer uses the same database. The receipt comes from a trusted verifier.
    # This commits a local admission only. It does not start a remote command.
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not eligible(db, receipt):
            return "blocked"
        prior = db.execute("SELECT generation, machine, image FROM admissions WHERE task=?",
                           (task,)).fetchone()
        if prior:
            return "recorded" if prior == receipt[:3] else "blocked"
        db.execute("INSERT INTO admissions VALUES (?,?,?,?)", (task, *receipt[:3]))
        return "admitted"


def claim(db, task, receipt):
    """Consume an admission at handoff. A lost reply needs reconciliation."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT generation, machine, image FROM admissions WHERE task=?",
                           (task,)).fetchone()
        if prior is None or not receipt or prior != receipt[:3]:
            return "blocked"
        if db.execute("SELECT 1 FROM claims WHERE task=?", (task,)).fetchone():
            return "reconcile"
        if not eligible(db, receipt):
            return "blocked"
        db.execute("INSERT INTO claims VALUES (?)", (task,))
        return "claimed"


class LateArrival(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "allocation.sqlite"
        self.controller = sqlite3.connect(path)
        self.observer = sqlite3.connect(path)
        self.addCleanup(self.controller.close)
        self.addCleanup(self.observer.close)
        self.controller.executescript("""
            CREATE TABLE policy(id INTEGER PRIMARY KEY, generation INTEGER, image TEXT);
            CREATE TABLE pending(request TEXT PRIMARY KEY);
            CREATE TABLE allocated(machine TEXT PRIMARY KEY, image TEXT);
            CREATE TABLE inventory(machine TEXT PRIMARY KEY, image TEXT, state TEXT);
            CREATE TABLE claims(task TEXT PRIMARY KEY);
            CREATE TABLE admissions(task TEXT PRIMARY KEY, generation INTEGER, machine TEXT, image TEXT);
            INSERT INTO policy VALUES (1,2,'base-v2');
            INSERT INTO allocated VALUES ('prior','base-v1'), ('replacement','base-v2');
            INSERT INTO inventory VALUES ('prior','base-v1','terminated'), ('replacement','base-v2','ready');
        """)
        self.assertTrue(eligible(self.controller, Rotation.receipt))

    def blocked(self):
        self.assertEqual(admit(self.controller, "job", Rotation.receipt), "blocked")
        self.assertEqual(self.controller.execute("SELECT count(*) FROM admissions").fetchone(), (0,))

    def test_late_warm_copy(self):
        with self.observer as db:
            db.execute("INSERT INTO allocated VALUES ('late','base-v1')")
            db.execute("INSERT INTO inventory VALUES ('late','base-v1','warm')")
        self.blocked()
        for state in ("termination-requested", "unknown"):
            with self.observer as db:
                db.execute("UPDATE inventory SET state=? WHERE machine='late'", (state,))
            self.blocked()
        with self.observer as db:
            db.execute("UPDATE inventory SET state='terminated' WHERE machine='late'")
        self.assertEqual(admit(self.controller, "job", Rotation.receipt), "admitted")
        self.assertEqual(admit(self.controller, "job", Rotation.receipt), "recorded")
        self.assertEqual(self.controller.execute("SELECT * FROM admissions").fetchall(),
                         [("job", 2, "replacement", "base-v2")])

    def test_local_artifact(self):
        # Use fixed Python bytes as a stand-in for the build. No image is pulled.
        patched = b"print('patched')"
        approved = sha256(patched).hexdigest()
        with self.observer as db:
            db.execute("UPDATE policy SET image=? WHERE id=1", (approved,))
            db.execute("UPDATE allocated SET image=? WHERE machine='replacement'", (approved,))
            db.execute("UPDATE inventory SET image=? WHERE machine='replacement'", (approved,))

        def submit(program):
            receipt = (2, "replacement", sha256(program).hexdigest(), "approved")
            state = admit(self.controller, "job", receipt)
            if state == "blocked":
                return state
            decision = claim(self.observer, "job", receipt)
            if decision != "claimed":
                return decision
            # Use exactly the checked bytes. No second lookup by mutable name.
            return subprocess.check_output([sys.executable, "-ISB", "-"],
                                           input=program, timeout=5).decode().strip()

        self.assertEqual(admit(self.controller, "job", None), "blocked")
        self.assertEqual(submit(b"print('old')"), "blocked")
        self.assertEqual(submit(patched), "patched")
        self.assertEqual(submit(patched), "reconcile")

    def test_revocation_after_enqueue(self):
        self.assertEqual(admit(self.controller, "job", Rotation.receipt), "admitted")
        with self.observer as db:
            db.execute("UPDATE policy SET generation=3, image='base-v3'")
        self.assertEqual(claim(self.controller, "job", Rotation.receipt), "blocked")
        # Even if v2 is later approved again, the old admission cannot be relabeled.
        with self.observer as db:
            db.execute("UPDATE policy SET generation=4, image='base-v2'")
        renewed = (4, *Rotation.receipt[1:])
        self.assertEqual(claim(self.controller, "job", Rotation.receipt), "blocked")
        self.assertEqual(claim(self.controller, "job", renewed), "blocked")
        self.assertEqual(self.controller.execute("SELECT count(*) FROM claims").fetchone(), (0,))
        self.assertEqual(admit(self.controller, "fresh", renewed), "admitted")
        self.assertEqual(claim(self.observer, "fresh", renewed), "claimed")

    def test_late_creation_before_claim(self):
        self.assertEqual(admit(self.controller, "job", Rotation.receipt), "admitted")
        with self.observer as db:
            db.execute("INSERT INTO pending VALUES ('unresolved')")
        self.assertEqual(claim(self.controller, "job", Rotation.receipt), "blocked")

    def test_replaced_machine_before_claim(self):
        self.assertEqual(admit(self.controller, "job", Rotation.receipt), "admitted")
        with self.observer as db:
            db.execute("UPDATE inventory SET state='terminated' WHERE machine='replacement'")
            db.execute("INSERT INTO allocated VALUES ('other','base-v2')")
            db.execute("INSERT INTO inventory VALUES ('other','base-v2','ready')")
        self.assertEqual(claim(self.controller, "job", Rotation.receipt), "blocked")
        self.assertEqual(claim(self.controller, "job", (2, "other", "base-v2", "approved")), "blocked")

    def test_lost_claim_reply(self):
        self.assertEqual(claim(self.controller, "job", Rotation.receipt), "blocked")
        self.assertEqual(admit(self.controller, "job", Rotation.receipt), "admitted")
        self.assertEqual(claim(self.observer, "job", Rotation.receipt), "claimed")
        # No evidence that the command ran. Another worker cannot take this claim.
        self.assertEqual(claim(self.controller, "job", Rotation.receipt), "reconcile")
        self.assertEqual(self.controller.execute("SELECT * FROM claims").fetchall(), [("job",)])

    def test_missing_create_reply(self):
        with self.observer as db:
            db.execute("INSERT INTO pending VALUES ('unresolved-create')")
        self.blocked()

    def test_approval_changed(self):
        with self.observer as db:
            db.execute("UPDATE policy SET generation=3, image='base-v3' WHERE id=1")
        self.blocked()


if __name__ == "__main__":
    unittest.main()
