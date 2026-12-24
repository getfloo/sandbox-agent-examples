# Is the screenshot from the same attempt as the browser trace?

A retry can leave a fresh screenshot beside an old trace. Capture both under one attempt ID, keep their expected digests outside the upload directory and publish a completion record last.

## Clone and run

Use Git, uv and Python 3.12. The first setup downloads Playwright and its Chromium browser. The replay uses three offline browser contexts with synthetic pages and no credentials.

```sh
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
uv run --no-project --python 3.12 --with playwright==1.58.0 python -m playwright install chromium
uv run --no-project --python 3.12 --with playwright==1.58.0 python benchmarks/browser-evidence/check.py
uv run --no-project --python 3.12 --with playwright==1.58.0 python -m unittest discover -s benchmarks/browser-evidence -v
```

Expect `PASS: partial upload hidden, stale trace rejected, fresh pair verified` and four passing tests.

The [capture](check.py) checks a distinct page marker and that marker's presence in the trace. The trusted collector records the two digests before transferring either file. The browser closes before the transfer.

1. The first transfer stops after the screenshot. A reader looking for a completion record sees no finished pair.
2. The second mixes the previous trace with a new screenshot. The collector rejects the copy.
3. The third publishes both files. Reading them back verifies both digests. A later byte change fails the [readback test](test_bundle.py).

Use an immutable prefix per job and attempt on [Floo](https://getfloo.com/docs/guides/resume-a-browser-task-from-a-checkpoint). Persist the expected digests in the application, export the files before sandbox termination and grant access only to authorized readers. A trace may contain page content and credentials.

The local fixture models storage with a temporary directory and keeps the receipt in memory. It tests accidental mixing after trusted capture. It cannot authenticate an untrusted producer, verify object-store durability or prove a hosted recovery time.

> Agent prompt: run the check and explain why two files with the correct names can still be an invalid result. Do not browse an external site.
