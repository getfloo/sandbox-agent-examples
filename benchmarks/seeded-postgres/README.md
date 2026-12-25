# Test a migration through an app before opening a PR

An empty database accepts a new required column. A pending approval created last month has no value for that column. Run the same request before and after the migration to catch the failure and check the history.

From the repository root on macOS or Linux, use Python 3.10 or later and PostgreSQL 17 with `initdb`, `pg_ctl` and `psql` on PATH. Run as an unprivileged user with permission to create local shared memory, a private socket in /tmp and a loopback listener.

```bash
python3 -IB benchmarks/seeded-postgres/check.py
```

Expect three passing integration tests across five temporary clusters. Each cluster uses a fresh data directory, has no TCP listener and accepts only local sockets in its private temporary directory. The fixture ignores existing database connection variables. A tiny HTTP app listens on a random loopback port. GET returns the request and revision. POST checks the revision before writing.

| Fixture | Required result |
|---|---|
| Add revision with NOT NULL immediately | PostgreSQL rejects the statement with SQLSTATE 23502. The app still returns request 7 as pending with both earlier events. |
| Backfill, then require revision | The app returns the old row at revision 1. A stale POST returns 412. The valid POST returns 204 and moves the row to revision 2. Repeating it returns 412 and leaves one approval event. |
| Start another clean cluster | No prior marker table. The app returns the original pending request again. |

## Can two attempts use the same request ID?

Both apps serve `/requests/7` on different loopback ports. The first adds a revision column. The second still sees the old schema and rejects its copy of request 7. The first must still return pending at revision 1.

The test raises an exception inside the second attempt. Its data directory must disappear, its port must refuse connections and the first app must still answer. Separate databases prevent these test writes from mixing. The two processes share an OS user, so this exercise provides no security boundary between untrusted jobs.

The [test](check.py) stops each HTTP server and database before removing its files. Everything is synthetic. The script requires no cloud credentials, hosted sandbox, Docker daemon or production database. This exercise tests local app and database behavior. For a hosted comparison, include provisioning, image setup, migration, assertions and teardown in the full workflow.

Agent prompt: Run all three tests. Explain why the migration passes on empty data, which old events must survive and how a clean rerun detects a reused database.
