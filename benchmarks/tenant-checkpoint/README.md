# Can two users resume different reviews called “today”?

Alice and Bob each save a draft under the same label. Kim loses access before the next request. Restart Postgres and the worker, then try each review again.

From the repository root, run as a regular user with uv and PostgreSQL 17 tools (`initdb` and `pg_ctl`) on PATH. Setup downloads the Python packages. The check starts a disposable Postgres cluster in a private temporary directory with TCP disabled.

```bash
uv run --isolated --no-project --python 3.12 --with langgraph==1.3.6 --with langgraph-checkpoint-postgres==3.3.0 --with 'psycopg[binary]==3.3.11' python -I benchmarks/tenant-checkpoint/check.py
```

Expect these lines and exit code 0.

```text
Saved three reviews under the same label. Revoked Kim.
Denied six requests. Restored A and B separately. Rejected replay.
```

The binary Psycopg package supplies libpq. [PostgresSaver](https://docs.langchain.com/oss/python/langgraph/add-memory) runs its setup once through an autocommit connection. Each request looks up the private thread ID again using the app, verified user, tenant and label. Cross-tenant requests in both directions, the wrong app, a missing user, a revoked user and a thread ID supplied as a label all fail.

The app and user are synthetic inputs to a trusted server. On Floo, derive them from the configured app and the [App sign-in](https://getfloo.com/docs/guides/app-auth) identity. Keep the database connection on the server. A thread ID is a lookup key, never proof of access.

This sequential test checks state recovery and application authorization. It skips live sign-in, row policies and simultaneous decisions. For a payment or email, record a separate [business receipt](https://getfloo.com/docs/guides/send-http-tasks-to-a-python-worker) before treating the action as complete.
