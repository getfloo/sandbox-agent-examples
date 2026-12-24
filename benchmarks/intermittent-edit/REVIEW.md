# Can an agent edit files while its test VM is off?

Run the same two edits on either side of an incorrect test result. Record what wakes the VM, when useful output arrives and what each correct repair costs. This protocol defines 1,000 sessions per configuration. There are no hosted results in this directory.

## Check the fixture offline

From a fresh checkout root with Git and Python 3.10 or later, run

```bash
python3 benchmarks/intermittent-edit/review.py smoke
python3 benchmarks/intermittent-edit/review.py plan > plan.jsonl
python3 benchmarks/intermittent-edit/review.py model
python3 -m unittest discover -s benchmarks/intermittent-edit -v
```

The smoke test skips waits and CPU padding. It launches four local Python processes and checks the fixture, each output and the exact diff. Expected SHA-256 values with UTF-8 and LF endings are

| Item | SHA-256 |
|---|---|
| Patch | `3dcd0003b568c164aa9cd4aa5d031142a25937c0c684e64da13e25ee0734e1dd` |
| Four stdout lines, including final newline | `6d85db949f77d4c9364fce3e61e02a4ddaa6892e89d2320d0d6af2bcb6c797b2` |
| Complete plan with IDs 1 through 1000 | `a8ae377f6d8a2ad789c8ba0887ff8589f5e5b5b96747b819b85053085d6b836e` |

For **one timed local session** run this from the same root. It uses one CPU for about 45 seconds in five minutes. Local elapsed time includes process launch and file work. Local files say nothing about hosted pause, isolation or billing.

```bash
(
  cd benchmarks/intermittent-edit || exit 1
  python3 - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from review import Local, run_session

with TemporaryDirectory() as root:
    print(run_session(lambda: Local(Path(root))))
PY
)
```

## Match the work

Use one fresh workspace per ID. Run one session at a time. Alternate provider order on odd and even IDs, rotating the first provider for three or more. Pair identical plan rows within the same region and time block. Pin the commit, driver location, SDK, Python version, image digest, plan, CPU request and cap, RAM, disk and network policy. Start with one vCPU and 512 MiB. Report unavailable shapes and pool or image differences as separate cohorts. For the [Awesome Tools pricing scenario](https://awesome.tools/blog/best-ai-agent-sandboxes), request two vCPUs and 4 GiB separately. [Floo rounds that request up](https://getfloo.com/docs/guides/sandbox-sizes#size-a-sandbox) to a large VM with four vCPUs. Label that cohort unmatched and keep the same single-threaded guest. Split fresh image builds from prepared templates. Record preparation and queue time even when outside the session.

| Nominal seconds | Operation | First required line |
|---|---|---|
| 0 to 5 | Create, seed files and run the baseline test | `AssertionError: (5000, 0, 599)` |
| 5 to 15 | Repeat immediately on unchanged files | Same error |
| 15 to 135 | Wait 120 seconds. At +60 read the source and write the wrong patch | No shell |
| 135 to 150 | Test the candidate | `AssertionError: (4999, 599, 0)` |
| 150 to 285 | Wait 135 seconds. At +60 read the candidate and correct it | No shell |
| 285 to 300 | Test the fix, read back the files and verify the patch | `3 cases passed` |

The guest pads each test to the requested wall time with a single busy loop after flushing its result. The 85% wait share is 255 / 300 nominal seconds, including two file operations per gap. Each gap starts at command return. Setup, transport, boot, cleanup and overruns extend actual time. Never subtract them from a bill. The fixed edits replace inference.

## Connect a reviewer driver

Import `run_session(create)` from [review.py](review.py) once per plan ID. No hosted driver or credentials ship here. A reviewer supplies a factory returning a workspace with these methods.

- `write(name, text)` and `read(name)` use the provider file API in a single working directory. Keep bytes unchanged.
- `command(seconds)` runs `python3 -B guest.py SECONDS` there and returns exit code, first stdout line without its newline and the driver's `time.monotonic()` timestamp when that line arrived. Drain both streams through exit. Keep the full trace and reject extra stdout. A buffered API measures time to completed response. Report it separately from streaming.
- `close()` requests immediate termination and checks resource removal. The caller also handles partial creation, timeout and teardown errors. Apply a 60-second deadline per operation and a 420-second session deadline. Record failures and verify cleanup even after a timeout.

Run separate cohorts for always attached, file-only idle and memory-preserving pause where supported. Log state before and after each edit and before each command using passive status or billing records. Include pause and wake calls in the timeline and charge them to that cohort. If an edit wakes the VM, attribute that latency to the edit. The next command may already be warm. Without a state trace, label the transition unknown. Never label the immediate command warm or a post-gap command a resume from timing alone.

The first timer starts before create and includes seed writes. The other three start before command dispatch. Each ends on receipt of the first complete expected line, never a ready signal. Report edit reads and writes separately. Preserve files across both gaps. Check live memory in a separate control by storing a random value only in a running interpreter, recording its digest outside, then reading that same variable after pause. A file match cannot prove this. Keep that process out of the repair workload.

## Count failures and reconcile usage

Append the returned dictionary plus `id`, `cohort` and `cleanup` to a JSONL file for each cohort. On failure write a row such as `{"id":1,"cohort":"A","cleanup":true,"failure":"timeout"}`. Keep one attempt per ID. Publish retries separately. Save raw provider receipts and traces for audit. The reducer checks row consistency and trusts the reviewer's evidence of state, timing and charges.

For a settled ledger use the following shape. Replace every example value with actual usage in one unit. Split bundled costs only where evidence permits. For inseparable charges put the whole amount in `other` and disclose the bundle. Hold the comparison if costs are unknown.

```json
{"cohort":"A","unit":"example units","settled":true,
 "usage":{"active":1,"warm":1,"other_attached":1,"standby":1,"storage":1,
          "worker":1,"prep":1,"network":1,"other":1}}
```

Run `python3 benchmarks/intermittent-edit/review.py summarize rows.jsonl ledger.json`. It requires 1,000 distinct IDs, counts failures by reason and reports nearest-rank p50, p95, maximum and sample count on successful sessions. Report timeout counts alongside those percentiles. Gross usage includes failed attempts and cleanup, divided by verified successes. Zero passes gives null. Report monthly minimum, shared usage, included credits, discounts, out-of-pocket invoice delta and currency separately. Never add a subscription to usage already covered by it.

## Reproduce the compute model

At [Floo's published rates](https://getfloo.com/pricing#pricing-schedule) a full small VM uses 0.0525 credits per hour, an attached idle one 0.01875 and 512 MiB of standby memory 0.0075. The calculator models 45 seconds at full CPU plus either 10 warm seconds across two gaps, 255 attached idle seconds or 255 seconds of memory alone. Across 1,000 passes those scenarios use 0.708333, 1.984375 and 1.187500 credits respectively. A second 512 MiB worker on standby throughout adds 0.625000 credits before execution. Actual transitions, startup, file storage and plan costs require separate accounting. No settled provider bill enters this model.

> Agent prompt: Run the offline smoke test and verify the plan hash. Explain which timing includes setup and what evidence would prove a file edit woke a machine. Do not create hosted resources.
