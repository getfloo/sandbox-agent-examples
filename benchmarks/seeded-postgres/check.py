"""Local integration test. Requires PostgreSQL 17 tools, Python 3.10+ and a non-root user."""
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

SEED = """
CREATE TABLE requests (id int PRIMARY KEY, status text NOT NULL);
CREATE TABLE history (sequence_no serial PRIMARY KEY, request_id int REFERENCES requests, event text NOT NULL);
INSERT INTO requests VALUES (7, 'pending');
INSERT INTO history (request_id,event) VALUES (7, 'submitted'), (7, 'reviewed');
"""
OLD = {"id": 7, "status": "pending", "events": ["submitted", "reviewed"]}
BAD = "ALTER TABLE requests ADD COLUMN revision int NOT NULL;"
FIX = """
BEGIN;
ALTER TABLE requests ADD COLUMN revision int;
UPDATE requests SET revision = 1 WHERE revision IS NULL;
ALTER TABLE requests ALTER COLUMN revision SET NOT NULL;
COMMIT;
"""


@contextmanager
def postgres():
    # Short socket path, private directory and no inherited PG* connection settings.
    with TemporaryDirectory(prefix="pg-job-", dir="/tmp") as tmp:
        data = str(Path(tmp) / "db")
        env = dict(PATH=os.environ["PATH"], HOME=tmp, LC_ALL="C")

        def run(*args, check=True):
            return subprocess.run(args, env=env, cwd=tmp, text=True,
                                  capture_output=True, check=check, timeout=60)

        def sql(query, check=True):
            return run("psql", "-XAt", "-h", tmp, "-p", "5432", "-U", "fixture",
                       "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose",
                       "-c", query, check=check)

        run("initdb", "-D", data, "-U", "fixture", "-A", "trust", "--no-locale", "-E", "UTF8")
        control = ["pg_ctl", "-D", data, "-w", "-t", "20"]
        try:
            run(*control, "-l", "fixture.log", "-o", f"-k {tmp} -c listen_addresses=''", "start")
            if sql("SHOW listen_addresses").stdout.strip():
                raise RuntimeError("unexpected TCP listener")
            sql(SEED)
            yield sql
        finally:
            if Path(data, "postmaster.pid").exists():
                run(*control, "-m", "fast", "stop")


@contextmanager
def app(sql):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.path != "/requests/7/approve":
                self.send_error(404)
                return
            if self.headers.get("If-Match") != '"1"':
                self.send_error(412)
                return
            # One SQL statement links the transition and its event, even on retry.
            row = sql("""
                WITH changed AS (
                    UPDATE requests SET status='approved', revision=revision+1
                    WHERE id=7 AND revision=1 AND status='pending' RETURNING id
                ), recorded AS (
                    INSERT INTO history (request_id,event)
                    SELECT id, 'approved' FROM changed RETURNING request_id
                )
                SELECT count(*) FROM recorded;
            """).stdout.strip()
            self.send_response(204 if row == "1" else 412)
            self.end_headers()

        def do_GET(self):
            if self.path != "/requests/7":
                self.send_error(404)
                return
            result = sql("""
                SELECT to_jsonb(r) || jsonb_build_object('events',
                    (SELECT jsonb_agg(event ORDER BY sequence_no)
                     FROM history WHERE request_id = r.id))
                FROM requests r WHERE id = 7;
            """).stdout.encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            revision = json.loads(result).get("revision")
            if revision is not None:
                self.send_header("ETag", f'"{revision}"')
            self.end_headers()
            self.wfile.write(result)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.05,))
        thread.start()
        try:
            yield server.server_address
        finally:
            server.shutdown()
            thread.join()


def read(address):
    client = HTTPConnection(*address, timeout=10)
    try:
        client.request("GET", "/requests/7")
        response = client.getresponse()
        if response.status != 200:
            raise RuntimeError(response.status)
        row = json.loads(response.read())
        if "revision" in row and response.getheader("ETag") != '"%d"' % row["revision"]:
            raise RuntimeError("wrong revision header")
        return row
    finally:
        client.close()


def approve(address, revision):
    client = HTTPConnection(*address, timeout=10)
    try:
        client.request("POST", "/requests/7/approve", headers={"If-Match": revision})
        response = client.getresponse()
        response.read()
        return response.status
    finally:
        client.close()


class Integration(unittest.TestCase):
    def test_overlapping_attempts_with_the_same_request_id(self):
        class FailedAttempt(Exception):
            pass

        with postgres() as first, app(first) as live:
            first(FIX)
            expected = dict(OLD, revision=1)
            with self.assertRaises(FailedAttempt):
                with postgres() as second, app(second) as other:
                    other_data = Path(second("SHOW data_directory").stdout.strip())
                    self.assertTrue(other_data.is_dir())
                    self.assertNotEqual(live, other)
                    self.assertEqual(read(live), expected)
                    self.assertEqual(read(other), OLD)
                    second("UPDATE requests SET status='rejected' WHERE id=7")
                    self.assertEqual(read(other), dict(OLD, status="rejected"))
                    self.assertEqual(read(live), expected)
                    raise FailedAttempt()

            self.assertFalse(other_data.exists())
            with self.assertRaises(ConnectionRefusedError):
                read(other)
            self.assertEqual(read(live), expected)

    def test_bad_migration_preserves_the_old_response(self):
        with postgres() as sql, app(sql) as address:
            self.assertEqual(read(address), OLD)
            failure = sql(BAD, check=False)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn("23502", failure.stderr)
            self.assertEqual(read(address), OLD)

    def test_backfill_first_then_one_approval(self):
        with postgres() as sql, app(sql) as address:
            self.assertEqual(read(address), OLD)
            sql(FIX)
            self.assertEqual(read(address), dict(OLD, revision=1))
            self.assertEqual(approve(address, '"0"'), 412)
            self.assertEqual(read(address), dict(OLD, revision=1))
            self.assertEqual(approve(address, '"1"'), 204)
            self.assertEqual(approve(address, '"1"'), 412)
            self.assertEqual(read(address), dict(OLD, revision=2, status="approved",
                                                 events=[*OLD["events"], "approved"]))
            sql("CREATE TABLE attempt_marker (id int)")
            data_dir = Path(sql("SHOW data_directory").stdout.strip())

        self.assertFalse(data_dir.exists())
        with self.assertRaises(ConnectionRefusedError):
            read(address)

        with postgres() as fresh, app(fresh) as address:
            self.assertEqual(fresh("SELECT to_regclass('public.attempt_marker') IS NULL").stdout, "t\n")
            self.assertEqual(read(address), OLD)


if __name__ == "__main__":
    unittest.main(verbosity=2)
