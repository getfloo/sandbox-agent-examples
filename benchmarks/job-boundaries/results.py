"""Final validation, atomic publication, a signed receipt and a writable SQLite fork."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest


def publish(root, run):
    expected = {f"{i:03}.txt": f"{i*i}\n".encode() for i in range(300)}
    attempt = root / run
    if {f.name for f in attempt.iterdir()} != set(expected):
        raise ValueError("wrong set")
    rows = {}
    for name, value in expected.items():
        path = attempt / name
        if path.is_symlink() or not path.is_file() or path.read_bytes() != value:
            raise ValueError("bad result")
        rows[name] = sha256(value).hexdigest()
    pending = root / "next.json"
    pending.write_text(json.dumps(dict(run=run, files=rows), sort_keys=True))
    pending.replace(root / "current.json")


def seed(folder):
    folder.mkdir()
    for i in range(300):
        (folder / f"{i:03}.txt").write_text(f"{i*i}\n")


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
            last.write_text("89401\n")
            publish(root, "two")
            info = json.loads(current.read_bytes())
            self.assertEqual((info["run"], len(info["files"])), ("two", 300))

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
            payload = json.dumps(dict(run="test-42", valid=300, manifest=sha256(body).hexdigest(),
                                      expires=deadline)).encode()
            report.write_bytes(payload)
            run_ssl("dgst", "-sha256", "-sign", key, "-out", signature, report)

            def available(now):
                frozen = report.read_bytes()
                status = run_ssl("dgst", "-sha256", "-verify", public, "-signature", signature,
                                 data=frozen, check=False)
                if status.returncode:
                    return False
                fields = json.loads(frozen)
                return fields["run"] == "test-42" and now < fields["expires"]

            self.assertTrue(available(deadline - 1))
            self.assertFalse(available(deadline))
            report.write_bytes(payload.replace(b'"valid": 300', b'"valid": 299'))
            self.assertFalse(available(0))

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
