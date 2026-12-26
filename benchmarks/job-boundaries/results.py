"""Final validation, atomic publication, a signed receipt and a writable SQLite fork."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


def validate(root, run):
    expected = {f"{i:03}.txt": f"{run} {i*i}\n".encode() for i in range(300)}
    attempt = root / run
    if {f.name for f in attempt.iterdir()} != set(expected):
        raise ValueError("wrong set")
    rows = {}
    for name, value in expected.items():
        path = attempt / name
        if path.is_symlink() or not path.is_file() or path.read_bytes() != value:
            raise ValueError("bad result")
        rows[name] = sha256(value).hexdigest()
    return json.dumps(dict(run=run, files=rows), sort_keys=True)


def publish(root, run):
    # One local publisher. Contending publishers use commit_set below.
    pending = root / "next.json"
    pending.write_text(validate(root, run))
    pending.replace(root / "current.json")


# A trusted controller runs this final aggregate check on a sealed candidate.
# The negative control stops AFTER writing the same receipt as a successful run.
VALIDATOR = """
import hashlib, json, pathlib, sys
payload = sys.stdin.buffer.read()
index = json.loads(payload)
total = 0
for name, digest in index["files"].items():
    data = pathlib.Path(name).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        sys.exit(2)
    total += int(data.split()[1])
if len(index["files"]) != 300 or total != 8955050:
    sys.exit(3)
print(sys.argv[1], hashlib.sha256(payload).hexdigest(), flush=True)
sys.exit(int(sys.argv[2]))
"""


def final_check(root, run, generation, *, fail_after_output=False):
    payload = validate(root, run).encode()
    return subprocess.run(
        [sys.executable, "-I", "-c", VALIDATOR, str(generation),
         "7" if fail_after_output else "0"],
        input=payload, cwd=root / run, capture_output=True, timeout=10)


def commit_set(root, run, generation, result, ready=None):
    # The result comes directly from the trusted checker, never from the evaluator.
    manifest = validate(root, run)
    receipt = f"{generation} {sha256(manifest.encode()).hexdigest()}".encode() + b"\n"
    if result is None or result.returncode != 0 or result.stdout != receipt:
        raise ValueError("missing or failed validation")
    if ready:
        ready.wait(timeout=15)
    with closing(sqlite3.connect(root / "controller.db")) as db, db:
        return db.execute("""
            UPDATE jobs SET manifest=?, generation=generation+1
            WHERE job='eval' AND authorized_attempt=? AND generation=?
        """, (manifest, run, generation)).rowcount


def read_set(root, manifest):
    # One trusted controller snapshot. Buffer this tiny set before returning any bytes.
    index = json.loads(manifest)
    files = index["files"]
    if set(files) != {f"{i:03}.txt" for i in range(300)}:
        raise ValueError("incomplete manifest")
    batch = {}
    for name, digest in files.items():
        path = root / index["run"] / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("missing result")
        data = path.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError("changed result")
        batch[name] = data
    return batch


def seed(folder):
    folder.mkdir()
    for i in range(300):
        (folder / f"{i:03}.txt").write_text(f"{folder.name} {i*i}\n")


def run_ssl(*args, check=True, data=None):
    return subprocess.run(["openssl", *args], check=check, input=data, capture_output=True, timeout=20)


def revision(connection):
    return connection.execute("SELECT n FROM t").fetchone()[0]


def copy_revision(reader, target, expected, progress=None):
    # One publisher. The private directory and the new path share a filesystem.
    if not reader.in_transaction or revision(reader) != expected:
        raise ValueError("requested revision unavailable")
    if target.exists():
        raise FileExistsError(target)
    with TemporaryDirectory(dir=target.parent) as staging:
        partial = Path(staging) / "partial.db"
        with closing(sqlite3.connect(partial)) as dest:
            reader.backup(dest, pages=1, progress=progress)
        with closing(sqlite3.connect(partial)) as check:
            if check.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("bad copy")
            if revision(check) != expected:
                raise ValueError("wrong revision")
        partial.rename(target)


def restore_saved(saved, branch, expected, digest):
    # Tiny trusted fixtures. Each agent gets a new folder, including fresh WAL paths.
    data = saved.read_bytes()
    if sha256(data).digest() != digest:
        raise ValueError("wrong backup bytes")
    with TemporaryDirectory(dir=branch.parent) as work:
        copy = Path(work) / "copy.db"
        copy.write_bytes(data)
        with closing(sqlite3.connect(copy)) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("bad copy")
            if revision(db) != expected:
                raise ValueError("wrong revision")
        branch.mkdir()
        copy.rename(branch / "work.db")


class Results(unittest.TestCase):
    def test_publish(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            seed(root / "one")
            publish(root, "one")
            current = root / "current.json"
            prior = current.read_bytes()
            second = root / "two"
            seed(second)
            last = second / "299.txt"
            last.unlink()
            with self.assertRaises(ValueError):
                publish(root, "two")
            self.assertEqual(prior, current.read_bytes())
            last.write_text("0\n")
            with self.assertRaises(ValueError):
                publish(root, "two")
            self.assertEqual(prior, current.read_bytes())
            last.write_text("two 89401\n")
            publish(root, "two")
            info = json.loads(current.read_bytes())
            self.assertEqual((info["run"], len(info["files"])), ("two", 300))

    def test_final_validator(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            for run in ("old", "candidate", "other"):
                seed(root / run)
            prior = validate(root, "old")
            with closing(sqlite3.connect(root / "controller.db")) as db:
                db.execute("""CREATE TABLE jobs(job TEXT PRIMARY KEY, authorized_attempt TEXT,
                                                generation INTEGER, manifest TEXT)""")
                with db:
                    db.execute("INSERT INTO jobs VALUES ('eval', 'candidate', 7, ?)", (prior,))
                failed = final_check(root, "candidate", 7, fail_after_output=True)
                passed = final_check(root, "candidate", 7)
                self.assertEqual((failed.returncode, passed.returncode), (7, 0))
                self.assertEqual(failed.stdout, passed.stdout)
                for rejected in (None, failed, final_check(root, "candidate", 6),
                                 final_check(root, "other", 7)):
                    with self.assertRaisesRegex(ValueError, "failed validation"):
                        commit_set(root, "candidate", 7, rejected)
                    self.assertEqual(db.execute("SELECT generation, manifest FROM jobs").fetchone(),
                                     (7, prior))
                self.assertEqual(commit_set(root, "candidate", 7, passed), 1)
                self.assertEqual(commit_set(root, "candidate", 7, passed), 0)
                row = db.execute("SELECT generation, manifest FROM jobs").fetchone()
                self.assertEqual(row, (8, validate(root, "candidate")))
                self.assertEqual(len(read_set(root, row[1])), 300)

    def test_competing_sets(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            for name in ("prior", "late", "replacement"):
                seed(root / name)
            prior = validate(root, "prior")
            with closing(sqlite3.connect(root / "controller.db")) as db:
                db.execute("""CREATE TABLE jobs(job TEXT PRIMARY KEY, authorized_attempt TEXT,
                                                generation INTEGER, manifest TEXT)""")
                with db:
                    db.execute("INSERT INTO jobs VALUES ('eval', 'replacement', 7, ?)", (prior,))

                def current():
                    return db.execute("SELECT generation, manifest FROM jobs WHERE job='eval'").fetchone()

                checked = {name: final_check(root, name, 7) for name in ("late", "replacement")}
                # Neither the superseded worker nor a broken replacement may displace prior.
                self.assertEqual(commit_set(root, "late", 7, checked["late"]), 0)
                final = root / "replacement" / "299.txt"
                final.write_text("replacement 89400\n")
                with self.assertRaisesRegex(ValueError, "bad result"):
                    commit_set(root, "replacement", 7, checked["replacement"])
                self.assertEqual(current(), (7, prior))
                final.write_text("replacement 89401\n")

                # Both approved callbacks carry the same original generation.
                names = ("late", "replacement", "replacement")
                ready = Barrier(len(names))
                with ThreadPoolExecutor(max_workers=len(names)) as pool:
                    calls = [pool.submit(commit_set, root, name, 7, checked[name], ready)
                             for name in names]
                    stale, first, second = [f.result() for f in calls]
                self.assertEqual((stale, first + second), (0, 1))
                self.assertEqual(commit_set(root, "replacement", 7, checked["replacement"]), 0)
                generation, body = current()
                self.assertEqual((generation, body), (8, validate(root, "replacement")))
                previous = json.loads(prior)["files"]
                self.assertTrue(all(previous[k] != v for k, v in json.loads(body)["files"].items()))
                # A reader that started before the switch can finish the original set.
                for frozen in (prior, body):
                    self.assertEqual(len(read_set(root, frozen)), 300)

    def test_download_after_switch(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            current = root / "current.json"
            for name in ("old", "new"):
                seed(root / name)
            publish(root, "old")
            pinned = current.read_text()
            last = root / "old" / "299.txt"
            saved = last.read_bytes()
            publish(root, "new")
            fresh = current.read_text()
            delivered = []
            # In both cases the new version has a valid file at exactly the same relative path.
            last.unlink()
            with self.assertRaisesRegex(ValueError, "missing result"):
                delivered.extend(read_set(root, pinned).values())
            last.write_bytes((root / "new" / "299.txt").read_bytes())
            self.assertEqual(last.stat().st_size, len(saved))
            with self.assertRaisesRegex(ValueError, "changed result"):
                delivered.extend(read_set(root, pinned).values())
            self.assertEqual(delivered, [])
            # Simulate recovery from a verified copy. A new download can use the new version.
            last.write_bytes(saved)
            for manifest, name in ((pinned, "old"), (fresh, "new")):
                expected = {f"{i:03}.txt": f"{name} {i*i}\n".encode() for i in range(300)}
                self.assertEqual(read_set(root, manifest), expected)
            self.assertEqual(current.read_text(), fresh)

    def test_report(self):
        with TemporaryDirectory() as trusted:
            keys = {}
            reports = {}
            grants = {("blue", "lee"), ("blue", "sam"), ("red", "lee")}
            day = 86400
            deadline = 30 * day

            def rotate(name):
                key, public = [Path(trusted) / f"{name}.{ext}" for ext in ("key", "pub")]
                run_ssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", key)
                run_ssl("pkey", "-in", key, "-pubout", "-out", public)
                keys[name] = public
                return key

            def issue(run, name, key, now, manifest):
                payload = json.dumps(dict(project="blue", run=run, valid=300, key_id=name,
                                          manifest=sha256(manifest).hexdigest(),
                                          expires=now + deadline)).encode()
                report, signature = [Path(trusted) / f"{run}.{ext}" for ext in ("json", "sig")]
                report.write_bytes(payload)
                run_ssl("dgst", "-sha256", "-sign", key, "-out", signature, report)
                reports[run] = name, report, signature
                return payload

            def download(project, reader, run, now):
                if (project, reader) not in grants or run not in reports:
                    return None
                # The app controls the key registry and report index.
                name, report, signature = reports[run]
                if name not in keys:
                    return None
                frozen = report.read_bytes()
                status = run_ssl("dgst", "-sha256", "-verify", keys[name], "-signature", signature,
                                 data=frozen, check=False)
                if status.returncode:
                    return None
                fields = json.loads(frozen)
                if (fields["project"], fields["run"], fields["key_id"]) != (project, run, name):
                    return None
                return frozen if now < fields["expires"] else None

            first = rotate("v1")
            with TemporaryDirectory() as working:
                job = Path(working)
                seed(job / "graded")
                publish(job, "graded")
                body = (job / "current.json").read_bytes()
                payload = issue("test-42", "v1", first, 0, body)
                self.assertEqual(download("blue", "lee", "test-42", 0), payload)
            self.assertFalse(job.exists())
            del body
            first.unlink()
            second = rotate("v2")
            with TemporaryDirectory() as working:
                job = Path(working)
                seed(job / "next")
                newer = issue("test-43", "v2", second, day, validate(job, "next").encode())
                self.assertEqual(download("blue", "sam", "test-43", day), newer)
            grants.remove(("blue", "lee"))
            self.assertIsNone(download("blue", "lee", "test-42", day))
            self.assertIsNone(download("red", "lee", "test-42", day))
            # Even a valid signature cannot authorize a different job.
            reports["test-99"] = reports["test-42"]
            self.assertIsNone(download("blue", "sam", "test-99", day))
            del reports["test-99"]
            self.assertEqual(download("blue", "sam", "test-42", day), payload)
            self.assertEqual(download("blue", "sam", "test-42", deadline - 1), payload)
            self.assertIsNone(download("blue", "sam", "test-42", deadline))
            self.assertEqual(download("blue", "sam", "test-43", deadline), newer)
            # Independent early-revocation case at day one.
            old = keys.pop("v1")
            self.assertIsNone(download("blue", "sam", "test-42", day))
            self.assertEqual(download("blue", "sam", "test-43", day), newer)
            keys["v1"] = keys["v2"]
            self.assertIsNone(download("blue", "sam", "test-42", day))
            keys["v1"] = old
            reports["test-42"][1].write_bytes(payload.replace(b'"valid": 300', b'"valid": 299'))
            self.assertIsNone(download("blue", "sam", "test-42", day))

    def test_interrupted_backup(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            source, published = root / "main.db", root / "revision-1.db"
            with closing(sqlite3.connect(source)) as writer, closing(sqlite3.connect(source)) as reader:
                self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
                writer.executescript("""
                    CREATE TABLE t(n INTEGER);
                    INSERT INTO t VALUES (1);
                    CREATE TABLE payload(data BLOB);
                    INSERT INTO payload VALUES (zeroblob(262144));
                """)
                reader.execute("BEGIN")
                self.assertEqual(revision(reader), 1)  # Pin the WAL snapshot.

                def interrupt(status, remaining, total):
                    self.assertTrue(0 < remaining < total)
                    self.assertFalse(published.exists())
                    writer.execute("UPDATE t SET n=2")
                    writer.commit()
                    raise InterruptedError("stopped after one page")

                with self.assertRaises(InterruptedError):
                    copy_revision(reader, published, 1, interrupt)
                self.assertFalse(published.exists())
                self.assertFalse(any(root.glob("*/partial.db")))
                self.assertEqual((revision(reader), revision(writer)), (1, 2))
                copy_revision(reader, published, 1)
                reader.rollback()
                with closing(sqlite3.connect(published)) as branch:
                    self.assertEqual(revision(branch), 1)
                    branch.execute("UPDATE t SET n=3")
                    branch.commit()
                self.assertEqual(revision(writer), 2)

                # A new connection cannot recreate revision 1 from the current file.
                with closing(sqlite3.connect(source)) as fresh:
                    fresh.execute("BEGIN")
                    lost = root / "lost.db"
                    with self.assertRaisesRegex(ValueError, "unavailable"):
                        copy_revision(fresh, lost, 1)
                    self.assertFalse(lost.exists())
                print("partial withheld, retry 1, original 2, branch 3, stale retry refused")

    def test_two_writers(self):
        def state(db):
            return db.execute("SELECT n, label FROM t CROSS JOIN payload").fetchone()

        with TemporaryDirectory() as d:
            root = Path(d)
            source, saved = root / "live.db", root / "saved.db"
            with (closing(sqlite3.connect(source)) as live,
                  closing(sqlite3.connect(source)) as pinned,
                  closing(sqlite3.connect(source)) as late):
                self.assertEqual(live.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
                live.executescript("""
                    CREATE TABLE t(n INTEGER);
                    INSERT INTO t VALUES (1);
                    CREATE TABLE payload(label TEXT, data BLOB);
                    INSERT INTO payload VALUES ('blue', zeroblob(262144));
                """)
                # Both transactions begin before the commit. Only one has read data.
                late.execute("BEGIN DEFERRED")
                pinned.execute("BEGIN DEFERRED")
                self.assertEqual(state(pinned), (1, "blue"))
                committed = False

                def advance(status, remaining, total):
                    nonlocal committed
                    if not committed:
                        self.assertTrue(0 < remaining < total)
                        self.assertFalse(saved.exists())
                        with live:
                            live.execute("UPDATE t SET n=2")
                            live.execute("UPDATE payload SET label='gold'")
                        committed = True

                copy_revision(pinned, saved, 1, advance)
                self.assertTrue(committed)
                self.assertEqual(state(pinned), (1, "blue"))
                self.assertEqual(state(late), (2, "gold"))
                with self.assertRaisesRegex(ValueError, "unavailable"):
                    copy_revision(late, root / "stale.db", 1)
                self.assertFalse((root / "stale.db").exists())

            digest = sha256(saved.read_bytes()).digest()
            both_writing = Barrier(2)

            def edit(folder, number, label):
                restore_saved(saved, folder, 1, digest)
                path = folder / "work.db"
                with closing(sqlite3.connect(path)) as branch, branch:
                    self.assertEqual(state(branch), (1, "blue"))
                    branch.execute("BEGIN IMMEDIATE")
                    branch.execute("UPDATE t SET n=?", (number,))
                    branch.execute("UPDATE payload SET label=?", (label,))
                    both_writing.wait(timeout=5)  # Both copies hold write transactions.
                    self.assertEqual(state(branch), (number, label))
                return path

            with ThreadPoolExecutor(max_workers=2) as pool:
                a = pool.submit(edit, root / "agent-a", 3, "green")
                b = pool.submit(edit, root / "agent-b", 4, "red")
                left, right = a.result(), b.result()
            self.assertFalse(left.samefile(right))
            for path, expected in ((saved, (1, "blue")), (source, (2, "gold")),
                                   (left, (3, "green")), (right, (4, "red"))):
                with closing(sqlite3.connect(path)) as db:
                    self.assertEqual(state(db), expected)
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(sha256(saved.read_bytes()).digest(), digest)
            print("pinned 1 blue, first read after commit 2 gold, branches 3 green and 4 red")

    def test_saved_revision(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            db, saved, other, branch = [root / n for n in ("live.db", "one.db", "other.db", "agent")]
            with closing(sqlite3.connect(db)) as live:
                live.executescript("""
                    PRAGMA journal_mode=WAL;
                    CREATE TABLE t(n INTEGER);
                    INSERT INTO t VALUES(1);
                    CREATE TABLE value(label TEXT);
                    INSERT INTO value VALUES('blue');
                """)
                live.execute("BEGIN")
                copy_revision(live, saved, 1)
                live.rollback()
                receipt = sha256(saved.read_bytes()).digest()
                live.executescript("UPDATE t SET n=2; UPDATE value SET label='gold';")

            # Every original connection is gone. A valid database can share the revision.
            other.write_bytes(saved.read_bytes())
            with closing(sqlite3.connect(other)) as alt:
                alt.executescript("UPDATE value SET label='grey';")
                self.assertEqual(revision(alt), 1)
                self.assertEqual(alt.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            with self.assertRaisesRegex(ValueError, "wrong backup bytes"):
                restore_saved(other, branch, 1, receipt)
            with self.assertRaisesRegex(ValueError, "wrong revision"):
                restore_saved(saved, branch, 2, receipt)
            self.assertFalse(branch.exists())

            restore_saved(saved, branch, 1, receipt)
            with closing(sqlite3.connect(branch / "work.db")) as fork:
                self.assertEqual(fork.execute("SELECT label FROM value").fetchone(), ("blue",))
                fork.executescript("UPDATE t SET n=3;")
            with self.assertRaises(FileExistsError):
                restore_saved(saved, branch, 1, receipt)
            for path, expected in ((saved, 1), (db, 2), (branch / "work.db", 3)):
                with closing(sqlite3.connect(path)) as item:
                    self.assertEqual(revision(item), expected)
            self.assertEqual(sha256(saved.read_bytes()).digest(), receipt)
            print("saved 1, source 2, branch 3, lookalike refused, retry preserved edits")

    def test_sqlite(self):
        with TemporaryDirectory() as d:
            source, branch = Path(d) / "main.db", Path(d) / "branch.db"
            with closing(sqlite3.connect(source)) as writer, closing(sqlite3.connect(source)) as reader:
                self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
                writer.executescript("CREATE TABLE t(n INTEGER); INSERT INTO t VALUES (1);")
                writer.execute("BEGIN IMMEDIATE")
                writer.execute("UPDATE t SET n=2")
                with closing(sqlite3.connect(branch)) as target:
                    reader.backup(target)
                writer.commit()
                with closing(sqlite3.connect(branch)) as other:
                    self.assertEqual(other.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                    self.assertEqual(other.execute("SELECT n FROM t").fetchone(), (1,))
                    other.execute("UPDATE t SET n=3")
                    other.commit()
                self.assertEqual(writer.execute("SELECT n FROM t").fetchone(), (2,))
                with closing(sqlite3.connect(branch)) as final:
                    self.assertEqual(final.execute("SELECT n FROM t").fetchone(), (3,))


if __name__ == "__main__":
    unittest.main(verbosity=2)
