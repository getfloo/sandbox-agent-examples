"""Final validation, atomic publication, a signed receipt and a writable SQLite fork."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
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


def commit_set(root, run, generation, ready=None):
    # Attempts are complete and immutable. Their IDs come from the controller.
    manifest = validate(root, run)
    if ready:
        ready.wait(timeout=15)
    with closing(sqlite3.connect(root / "controller.db")) as db, db:
        return db.execute("""
            UPDATE jobs SET manifest=?, generation=generation+1
            WHERE job='eval' AND authorized_attempt=? AND generation=?
        """, (manifest, run, generation)).rowcount


def seed(folder):
    folder.mkdir()
    for i in range(300):
        (folder / f"{i:03}.txt").write_text(f"{folder.name} {i*i}\n")


def run_ssl(*args, check=True, data=None):
    return subprocess.run(["openssl", *args], check=check, input=data, capture_output=True, timeout=20)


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

                # Neither the superseded worker nor a broken replacement may displace prior.
                self.assertEqual(commit_set(root, "late", 7), 0)
                final = root / "replacement" / "299.txt"
                final.write_text("replacement 89400\n")
                with self.assertRaisesRegex(ValueError, "bad result"):
                    commit_set(root, "replacement", 7)
                self.assertEqual(current(), (7, prior))
                final.write_text("replacement 89401\n")

                # Both approved callbacks carry the same original generation.
                names = ("late", "replacement", "replacement")
                ready = Barrier(len(names))
                with ThreadPoolExecutor(max_workers=len(names)) as pool:
                    calls = [pool.submit(commit_set, root, name, 7, ready) for name in names]
                    stale, first, second = [f.result() for f in calls]
                self.assertEqual((stale, first + second), (0, 1))
                self.assertEqual(commit_set(root, "replacement", 7), 0)
                generation, body = current()
                self.assertEqual((generation, body), (8, validate(root, "replacement")))
                previous = json.loads(prior)["files"]
                self.assertTrue(all(previous[k] != v for k, v in json.loads(body)["files"].items()))
                # A reader that started before the switch can finish the original set.
                for frozen in (prior, body):
                    index = json.loads(frozen)
                    self.assertEqual(len(index["files"]), 300)
                    for name, digest in index["files"].items():
                        raw = (root / index["run"] / name).read_bytes()
                        self.assertEqual(sha256(raw).hexdigest(), digest)

    def test_report(self):
        with TemporaryDirectory() as trusted:
            key, public = [Path(trusted) / f for f in ("key.pem", "public.pem")]
            run_ssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", key)
            run_ssl("pkey", "-in", key, "-pubout", "-out", public)
            with TemporaryDirectory() as working:
                job = Path(working)
                seed(job / "graded")
                publish(job, "graded")
                body = (job / "current.json").read_bytes()
            self.assertFalse(job.exists())
            report, signature = [Path(trusted) / f for f in ("report.json", "report.sig")]
            deadline = 30 * 86400
            payload = json.dumps(dict(project="blue", run="test-42", valid=300, manifest=sha256(body).hexdigest(),
                                      expires=deadline)).encode()
            report.write_bytes(payload)
            run_ssl("dgst", "-sha256", "-sign", key, "-out", signature, report)

            # The signature protects the report. App permissions can change at any time.
            grants = {("blue", "lee"), ("blue", "sam"), ("red", "lee")}

            def download(project, reader, run, now):
                if (project, reader) not in grants:
                    return None
                frozen = report.read_bytes()
                status = run_ssl("dgst", "-sha256", "-verify", public, "-signature", signature,
                                 data=frozen, check=False)
                if status.returncode:
                    return None
                fields = json.loads(frozen)
                if (fields["project"], fields["run"]) != (project, run) or now >= fields["expires"]:
                    return None
                return frozen

            day_one = 86400
            self.assertEqual(download("blue", "lee", "test-42", 0), payload)
            grants.remove(("blue", "lee"))
            self.assertIsNone(download("blue", "lee", "test-42", day_one))
            self.assertIsNone(download("red", "lee", "test-42", day_one))
            self.assertIsNone(download("blue", "sam", "test-99", day_one))
            self.assertEqual(download("blue", "sam", "test-42", day_one), payload)
            self.assertEqual(download("blue", "sam", "test-42", deadline - 1), payload)
            self.assertIsNone(download("blue", "sam", "test-42", deadline))
            report.write_bytes(payload.replace(b'"valid": 300', b'"valid": 299'))
            self.assertIsNone(download("blue", "sam", "test-42", day_one))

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
