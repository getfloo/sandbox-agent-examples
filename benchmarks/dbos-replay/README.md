# Will my agent repeat a model call after a worker crash?

A Pydantic AI agent classifies a synthetic report. The next step starts, writes an attempt marker and exits the worker before returning. A new process starts [DBOS](https://pydantic.dev/docs/ai/harness/dbos/) with the same application version, executor ID and local Postgres database. It retrieves the existing workflow without submitting the report again.

Run as a regular user from the repository root with uv and PostgreSQL 17 tools (`initdb` and `pg_ctl`) on PATH.

```bash
uv run --isolated --no-project --python 3.12 --with 'pydantic-ai-harness[dbos]==1.0.0' --with dbos==3.9.0 python -I benchmarks/dbos-replay/check.py
```

Setup downloads packages. The test runs a local function as the model and starts Postgres in a private temporary directory with TCP disabled. It needs no API key. The first child exits with code 75 on purpose. Expect the parent to exit with code 0 and print the following line.

```text
One model call. Two finish attempts. One recovered result.
```

The counters in the temporary directory measure what ran. DBOS recovers the saved response from Postgres. An interrupted step can run again. If a provider took an action before the step recorded its result, check the provider's receipt or use its idempotency key before retrying. This test covers a completed response followed by one interruption. It does not cover a lost model response or a provider charge.
