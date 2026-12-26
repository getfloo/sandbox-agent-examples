# Did the agent save the report?

Four runs say “Report saved”. Every worker exits zero. The app accepts only the report whose revision and total match the request.

## Run locally

Use Git, Python 3.12 and uv in a fresh directory. The first run downloads the Python package. No model or sandbox credentials are needed.

```sh
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
uv run --no-project --python 3.12 --with openai-agents==0.26.0 python benchmarks/tool-receipt/run_check.py
uv run --no-project --python 3.12 --with openai-agents==0.26.0 python -m unittest discover -s benchmarks/tool-receipt -v
```

Expect five passing tests and these replay lines.

```text
missing rejected
stale rejected
wrong rejected
ok accepted
PASS: 4 success messages, 1 verified report, 1200 cents
```

## What the application checks

1. The [SDK runner](run_check.py) uses a scripted model with tracing disabled. The app supplies the owner and expected job through local context. The tool call names only the job. A different ID cannot start the worker.
2. The [trusted worker](total.py) runs in a new temporary directory. It gets a list of integer cents, the revision and the synthetic failure mode. The app checks the exit code, exact file, revision and cents before committing a receipt.
3. The app stores the bytes and digest outside the worker. It matches the tool output to the receipt from this invocation. A repeat can produce the same report. Different bytes for the same owner, job and revision cannot replace the saved report.

The tests also cover an omitted call after success and two owners with the same job ID. Use one context per active run. The temporary database survives worker exit and is reopened before cleanup. Its unique key protects the stored report, not the cost of executing a retry.

For a [Floo deployment](https://getfloo.com/docs/guides/openai-agents-sdk), keep the model client, authenticated owner and expected inputs in your app. The model provider runs inference. A separate Agent Computer can run the requested command. Save validated output to durable storage before terminating it. The local subprocess checks trusted test code only. It does not provide a security boundary or test a hosted provider.

> Agent prompt: run the offline fixture after installing the dependency. Explain why the stale report fails even when its amount is correct. Do not configure a key or call a remote service.

## Can the web app still answer while a shell tool is running?

Run this separate example on macOS or Linux with Python 3.10 or later. From a fresh directory, use

```bash
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
python3 benchmarks/tool-receipt/web_job.py
python3 -m unittest discover -s benchmarks/tool-receipt -p check_web.py -v
```

Expect `PASS web requests during shell work, one verified report` and three passing tests. No SDK or network access is needed after cloning.

The [WSGI fixture](web_job.py) returns 202 for Alice's report. The driver starts a fixed shell script in a fresh directory, then holds it at a pipe read. While the process is alive the same app answers a health request and reports the job as running to Alice. Bob gets 404 on submission and status checks. The shell receives neither the WSGI environment nor app credentials. It reads a test mode on stdin. No request supplies shell text.

The collector accepts 1,200 cents after the shell exits. It rejects 1,199 cents, a nonzero exit and a timeout. Each working directory is removed before the final status check.

This is an in-process contract test with synthetic identities and one in-memory job. The harness invokes requests directly. It does not test network latency, real sign-in, queue durability, a hosted VM or isolation. Never run customer code through this local shell. In a deployed app, authenticate on the server, persist the job before returning 202 and dispatch it from a separate worker into a fresh sandbox. Keep credentials in the app.

> Agent prompt: Run the local web job and tests. Identify the checks that run while the shell is blocked and the cases where the app must withhold the result.

## What if the tool saved a file but the reply was lost?

A scripted command writes `job-17 revision-2 1200` and loses its reply. The app checks the saved file before deciding whether another command is needed. The [seven tests](recovery/test_recovery.py) run the released OpenAI Agents SDK and Floo adapter against a simulated transport. The model is scripted. No keys, hosted sandbox or shell command execution are needed.

Run from a fresh directory with Git and uv. The first run downloads the packages.

```bash
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
uv run --no-project --python 3.12 --with openai-agents-floo==0.1.0 python -m unittest discover -s benchmarks/tool-receipt/recovery -v
```

Expect `Ran 7 tests` and `OK`. The reconnect and restore test checks one write across two sandbox IDs.

| What happened | What the replay checks |
|---|---|
| Reply lost after the write | Reconnect to the original ID. Read the receipt and compare the job, revision and cents. |
| Lookup fails or the name points to another ID | Stop without creating a replacement or touching the other sandbox. |
| Original sandbox gone | Restore the file under a new ID only with a saved local snapshot. A missing snapshot stops recovery. |
| Runner exits | Runner closes its own session. The app closes a session it passed to Runner. |

A file can verify this synthetic result. For a payment or message, reconcile the destination’s own receipt using the original operation ID. This test cannot establish delivery, VM persistence or hosted recovery time.

> Agent prompt: Run the recovery tests. Trace the lost reply and identify where the app rejects stale bytes. Keep the write count at one.

## Do 100 open chats need 100 sandboxes?

Run [chat.py](chat.py) on Linux or macOS with uv. The first run may download Python and the SDK. No key, model or account is required.

```bash
uv run --no-project --python 3.12 benchmarks/tool-receipt/chat.py
```

Expect five tests. The client uses `floo-sandbox==0.7.0` with a simulated service. The test scripts the model’s choices and runs a fixed Python inventory check in a fresh local directory for each tool call. Local directories do not prove tenant isolation.

- 90 text turns make zero sandbox creates. Ten tool turns produce ten out-of-stock reports.
- The app records the sandbox ID and successful exit in SQLite, then drops its handles before importing the reports. A fresh controller uses `Sandbox.from_id` and `sb.filesystem.read_bytes` to collect each result without another command. It verifies job and contents, saves the result outside the workspace, then requests termination. Reopening all ten reports reads only the app database.
- Two tabs contend for the same turn. One dispatch wins. Reusing that turn with different input fails. Two distinct chats under one owner can each use the same turn number.
- The collector refuses another owner, a missing exit confirmation and a mismatched job. It leaves an uncertain job for reconciliation. The fixture removes all temporary directories at exit.

The caller must authenticate the owner and check access to the chat. The fixture assumes one collector and a trusted tool with tiny output. For a live app, record cleanup separately, bound retries and reconcile unresolved jobs before the machine expires. A file alone cannot confirm an external side effect. This test requests a five-minute lifetime and blocked network access. It does not measure hosted enforcement or latency.

The commands run serially. For a **modeled simultaneous peak**, ten small test VMs need ten free Agent Computer vCPUs. If each has its own attached one-vCPU Lite worker, ten pairs need twenty. With sixteen free vCPUs, admit at most eight pairs. Check the [current limits](https://getfloo.com/docs/guides/sandbox-limits).

For 100 repetitions of this mix, assume each of the 1,000 tool calls uses three attached seconds at one full vCPU, then five warm seconds at the CPU floor. At [Floo’s small VM rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing), `1000 × (3 × 0.0525 + 5 × 0.01875) / 3600` gives 0.069792 credits rounded. If a separate 512 MiB worker also spends 60 seconds on RAM standby per tool, add `1000 × 60 × 0.0075 / 3600 = 0.125` credits. The example does not time these waits. Add active worker time, extra attachment time, retries, app, database, model, storage, transfer and plan costs separately.

Agent prompt: Run the check. Show why a second tab cannot trigger a second inventory scan, then identify which data the app must keep if the worker exits.
