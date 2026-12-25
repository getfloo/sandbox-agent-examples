# Is my two-hour Python job still running?

Keep the process under a supervisor that outlives the viewer. After a disconnect, ask the original job for a fresh response before deciding to launch anything. A saved PID alone can belong to another process.

From the repository root on macOS or Linux, use Bash and uv.

```bash
bash benchmarks/long-job/continuity/check.sh
```

Setup can download Python 3.12 and the hash-pinned [Floo Python SDK 0.7.0](https://pypi.org/project/floo-sandbox/0.7.0/). Expect four process tests, one SDK test and one cost check, including these lines.

```text
same PID and marker | simulated 7200 s | 1250 cents | one launch
modeled VM credits | 15 min at CPU floor + 105 min full | 0.0965625
```

## What survives a disconnect?

The [local job](job.py) reads a synthetic CSV in place of a download. It holds the total in RAM. A short-lived reader closes a Unix socket without collecting the response. The test removes the input. A new reader asks for status at simulated second 7,199. It checks a fresh request ID, the previous request ID, job, attempt, source digest, PID and the random marker created inside the running process. At second 7,200 the supervisor checks the final result and exit code.

The [interruption test](check.py) ends the process before completion. Its start record remains. An exclusive local file prevents a second launch in the same directory. A stale reply, changed identity or partial result cannot establish success. The start record cannot reconstruct the in-memory total.

The fixture trusts its own processes. The random marker checks process continuity only. A real app needs a durable claim shared by its dispatchers, authenticated readers and an independent decision on whether a failed attempt is safe to repeat.

## Which clock applies on Floo?

The [SDK check](sdk.py) uses an in-memory client. It verifies a 9,000-second Agent Computer lifetime and an 8,100-second command timeout reach separate SDK methods. The original process reports exit 7 while the reopened Agent Computer reports unfinished. Only one command was submitted. Reopening by ID cannot reconstruct the original command handle.

For a [regular Agent Computer](https://getfloo.com/docs/guides/sandbox-lifetime#can-i-keep-one-python-process-running-for-two-hours), the supervisor owns the handle and drains output. The browser can come and go. A failed machine can lose the process. If starting over is unacceptable, change the workload to persist recoverable progress before relying on it.

The local program uses a simulated clock and an actual socket disconnect. It makes no network download during the tests and runs no hosted workload. The [rate model](https://getfloo.com/docs/guides/sandbox-sizes#pricing) assumes a 512 MiB VM stays attached for 120 minutes, including a 15-minute download at the 0.25-vCPU floor and 105 minutes at one full vCPU. Add setup, retries, any worker, storage, transfer and plan fees separately.
