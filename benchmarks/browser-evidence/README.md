# Is the screenshot from the same attempt as the browser trace?

A retry can leave a fresh screenshot beside an old trace. Capture both under one attempt ID, keep their expected digests outside the upload directory and publish a completion record last.

## Clone and run

Use Git, uv and Python 3.12. The first setup downloads Playwright and its Chromium browser. The upload check uses offline pages. The download check starts a temporary HTTP server on 127.0.0.1. Both use synthetic data and need no account.

```sh
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
uv run --no-project --python 3.12 --with playwright==1.58.0 python -m playwright install chromium
uv run --no-project --python 3.12 --with playwright==1.58.0 python -B benchmarks/browser-evidence/check.py
uv run --no-project --python 3.12 --with playwright==1.58.0 python -B benchmarks/browser-evidence/download.py
uv run --no-project --python 3.12 --with playwright==1.58.0 python -B -m unittest discover -s benchmarks/browser-evidence -v
```

Expect ten passing tests and these three lines.

```text
PASS: partial upload hidden, stale trace rejected, fresh pair verified
{"attempt": 2, "bytes": 163840, "verified": true}
PASS: cancelled download, stale profile detected, clean retry, private pair removed
```

The [capture](check.py) checks a distinct page marker and that marker's presence in the trace. The trusted collector records the two digests before transferring either file. The browser closes before the transfer.

1. The first transfer stops after the screenshot. A reader looking for a completion record sees no finished pair.
2. The second mixes the previous trace with a new screenshot. The collector rejects the copy.
3. The third publishes both files. Reading them back verifies both digests. A later byte change fails the [readback test](test_bundle.py).

Use an immutable prefix per job and attempt on [Floo](https://getfloo.com/docs/guides/resume-a-browser-task-from-a-checkpoint). Persist the expected digests in the application, export the files before sandbox termination and grant access only to authorized readers. A trace may contain page content and credentials.

The local fixture models storage with a temporary directory and keeps the receipt in memory. It tests accidental mixing after trusted capture. It cannot authenticate an untrusted producer, verify object-store durability or prove a hosted recovery time.

> Agent prompt: run the check and explain why two files with the correct names can still be an invalid result. Do not browse an external site.

## Can a retry reuse the cancelled profile?

For a clean job, start a fresh context without saved state. The [download check](download.py) exercises one local Chromium process.

1. A loopback server sends the first 64 KiB of a 160 KiB file and holds the rest. Playwright cancels the download. The interrupted attempt publishes nothing.
2. A control context deliberately reloads the synthetic storage state. Cookies, local storage and IndexedDB return. A separate retry under the same origin starts with all three empty and no Cache Storage entries.
3. Download the file again and compare every byte. After the context closes, the browser's temporary file is gone. The explicit copy made with `save_as` remains until the application deletes it.
4. Mask the account field and change its text. The two PNGs match. The trace still contains the private test marker. The fixture embeds the screenshot SHA-256 and attempt in a trace group and rejects a modified screenshot.
5. Use a private folder per owner, job and attempt. The [controller checks](test_download.py) reject an oversized trace before publication, a duplicate and an unauthorized read after revocation. The example's 1 MiB compressed trace budget applies after capture. Limit temporary disk separately.

The summary exposes only the attempt, length and verification flag. The raw trace stays private. Masking a screenshot does not sanitize the trace. For sensitive jobs, avoid recording private steps.

The example checks browser disconnection, context closure and temporary folder removal. These checks cannot establish guest teardown or isolation between customers. For a [Floo browser job](https://getfloo.com/docs/guides/run-a-browser-in-a-sandbox), export verified results before terminating the Agent Computer.

> Agent prompt: Run both local replays. Explain what came back after restoring the cancelled profile, why a trace can reveal masked text and which files the controller must remove. Use only the supplied pages.

[Resume a review across two browser tabs](approval/). Check a lost reply, a revoked login and an expired approval with an offline service.
