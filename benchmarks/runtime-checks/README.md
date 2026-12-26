# What does a passing agent job prove?

From the repository root, run each section separately. The fixtures use synthetic inputs. No provider credentials or hosted jobs are needed.

## Reuse Chromium and replay the London clock change

In a Python 3.12 environment with Playwright 1.58.0 and its matching Chromium already installed, run:

```bash
python3 benchmarks/runtime-checks/browser.py
```

For a new environment, install [Playwright and Chromium](https://playwright.dev/python/docs/browsers) once when building the image. Use `python3 -m pip install playwright==1.58.0` and `python3 -m playwright install --with-deps chromium` in a supported Linux build. Keep the browser path readable by the job user.

Expect two fresh launches reporting Chromium 145.0.7632.6 on macOS and Linux amd64 or 145.0.7632.0 on Linux arm64 and local times `00:30 02:30 01:30 01:30`. Each offline context starts without the prior cookie. The page reads four fixed UTC instants in Europe/London. A browser version check does not establish an image cache hit, host isolation or image digest.

## Can two fresh jobs use one image without installing a browser?

Use uv and a local Docker builder with Linux containers on amd64 or arm64. Setup downloads public packages and the [Playwright Python base](https://playwright.dev/python/docs/docker). The two jobs have networking disabled and run only synthetic HTML. Use a trusted local Docker context and builder.

```bash
uv run --no-project --python 3.12 benchmarks/runtime-checks/browser_image.py
```

The script checks both platform recipes from floo-sandbox 0.7.0 against the pinned [1.58.0 digests](https://mcr.microsoft.com/v2/playwright/python/manifests/v1.58.0-noble). It builds for the local engine architecture once, then runs the same image ID in two disposable containers with read-only roots. Expect both London checks above and one local image ID. Add `--recipes-only` to skip Docker and browser execution. Neither mode measures a hosted build, cache hit or startup time.

The SDK sends requests to a local fake. Prebuilding the recipe starts zero jobs and returns no filesystem snapshot ID. Two jobs use the prepared recipe. Changing a build step and evicting the original recipe each trigger one extra image check in this script. Each create sequence returns one job. The fake chooses which recipes are ready. Hosted build time, layer reuse and retention remain unmeasured.

## Install only approved wheels

Use Python 3.12 with pip 24+ and system timezone data on Linux or macOS. The first script checks one wheel. The second checks an app and its dependency in fresh targets. Never generate your approval hash from an untrusted download.

```bash
python3 benchmarks/runtime-checks/london.py
python3 benchmarks/runtime-checks/wheelhouse.py
```

The March 29, 2026 inputs skip 01:30. The October 25 inputs both display 01:30 with different offsets and folds. [wheelhouse.py](wheelhouse.py) runs pip download against a local directory standing in for a mirror, renames the directory, then installs from the staged files alone. The application requires clock-fixture 1.0 or later. The approved lock pins both packages to 1.0 with SHA-256 hashes. A Python audit hook stops pip on socket connect or address lookup.

```text
2 staged, 2 installed, London fold=1
reused environment would install only brief-fixture despite missing clock wheel
same resolver with --ignore-installed rejected the missing wheel
rejected unpinned, changed and missing dependency
```

The script removes the dependency wheel and adds a previously installed copy to the resolver’s search path. The first dry run succeeds despite the incomplete directory. Repeat with `--dry-run --ignore-installed` and pip refuses the same directory. The final install into an empty target fails too. All steps disable the pip cache.

The replay uses synthetic wheels and no mirror credentials. It does not test a private route or a hosted firewall. [Check the Floo SDK network settings offline](../package-mirror/) before choosing between staging files and allowing a mirror hostname.

## What if a user enters 01:30 in London?

Run with Python 3.10+ and the IANA timezone database. The test reads fixed local inputs, without changing the host clock or timezone.

```bash
python3 benchmarks/runtime-checks/local_input.py
```

[local_input.py](local_input.py) reverses the four UTC examples above. It tries both [fold values](https://docs.python.org/3/library/zoneinfo.html), converts each candidate to UTC and back, then keeps the distinct instants that reproduce the input.

- On March 29, 2026, neither candidate returns 01:30. Reject it even if an offset was supplied. 02:30 resolves to 01:30 UTC.
- On October 25, 01:30 requires a choice. +0100 selects 00:30 UTC and +0000 selects 01:30 UTC. The replay rejects +0200, then checks that repeating the first choice still leaves two distinct UTC instants.

On Linux or macOS, replay each attempt in a fresh process with a temporary SQLite database. The process gets its own `TZ`. Fixed instants keep the test independent of the clock.

```bash
python3 benchmarks/runtime-checks/calendar_retry.py
```

The first London occurrence commits and loses its reply. The second commits before the first retries under UTC. A unique key on calendar ID and UTC instant keeps two rows after both retries. Reusing the first key with different input fails. The receipt covers the SQLite write only. For a once-daily job, key by calendar and business date instead. No scheduler runs.

Check the Python SDK requests with uv. Setup can download the pinned package. The service is a local fake.

```bash
uv run --no-project --python 3.12 benchmarks/runtime-checks/runtime_requests.py -v
```

Expect two tests. Only the first command sends the London override. A successful command exit and a volume commit are separate requests. The fake cannot verify remote timezone data or file persistence.

## Separate block and file entry failures

Use a local Docker context on a Unix socket with the `python:3.12-bookworm` image and no DOCKER_HOST. The script refuses to pull an image. It starts a disposable network-disabled container with four small temporary filesystems and a read-only root.

```bash
bash benchmarks/runtime-checks/disk.sh
```

The first two probes fill a 64 KiB temporary filesystem and exhaust the file entries on a second mount. After each failure the peer mount must accept a write and return the same bytes.

[The save check](disk.py) frees the probe's scratch blocks and reuses the first mount. A Python process writes revision 1 to a temporary file, flushes it and replaces the result on the same filesystem. The parent retains its digest. The next process tries to write more than 96 KiB. It exits on ENOSPC with a partial file. The peer must remain writable while the disk is full. A fresh reader rejects the partial file's digest and another verifies the committed bytes, owner, revision and total.

```text
revision=2 interrupted on ENOSPC, peer B verified
fresh process recovered A revision=1 total=42
```

A second directory on the full disk fails too. Renaming the complete revision across mounts fails with EXDEV. The writer rejects a short copy, verifies the complete copy against the original receipt and replaces the file on the destination. Next the checkpoint fills while scratch remains writable. A fresh process must still recover revision 1.

```text
same disk ENOSPC, cross-device EXDEV, destination copy verified
checkpoint ENOSPC, scratch writable, previous checkpoint verified
```

The fourth filesystem models a separately sized destination. Pending writes to a [Floo volume](https://getfloo.com/docs/guides/sandbox-files#write-to-a-volume) on a disk-backed Agent Computer use its own disk.

This simulates a single notebook writer with Python processes in one local container. The temporary files disappear when the container exits. For hosted acceptance, check the saved output and the other student's write separately on two Agent Computers. A saved result cannot restore live variables.

## Distinguish a failed command from a memory diagnosis

Use uv to load the pinned client. Package setup can access the registry.

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/runtime-checks/status.py
```

The pinned SDK's sizing helpers select 4 vCPUs and 8,192 MiB for 5,723 MiB (6 billion bytes rounded up) and 6,144 MiB (6 GiB), including request/limit pairs. The helpers are release-specific. Neither request enforces a strict 6 GB ceiling.

A real child exits with 137. The SDK reads synthetic completion records for that code, signal 9 and a timeout, returning 137, 137 and -1. No signal or memory pressure is generated.

The app checks an invented monitor record against the job, machine, attempt and process instance. Six cases stay unknown, including a missing record, a group counter and a prior attempt. Only a matching process kill is accepted. A timeout stays a timeout. A [Linux group counter](https://docs.kernel.org/admin-guide/cgroup-v2.html#memory-interface-files) alone cannot identify a process. This test assumes a trusted monitor and supplies no evidence that a hosted job exposes that event.

The same script also calls `Sandbox.poll()` and the child command's `wait()` through an offline transport. A worker and a command can both report 137 while the child Agent Computer has no exit code. Move the synthetic event between them. Only the named process may get the diagnosis.

```text
synthetic event=worker: worker=matched memory kill, command=unknown
synthetic event=child: worker=unknown, command=matched memory kill
child poll=None, command=137, worker=137, missing and restarted commands kept separate
```

A missing command return code and an interrupted command raise different SDK errors in the replay. Neither result inherits the worker's code. Keep the original attempt pending until its result and cleanup can be reconciled.

Agent prompt: Which process would you resize if the event matched only the worker? What evidence is still missing for the command?

## Compare interactive jobs alone and during a batch

```bash
python3 benchmarks/runtime-checks/compare.py
python3 -m unittest discover -s benchmarks/runtime-checks -p test_compare.py -v
```

[compare.py](compare.py) uses invented traces. No jobs run. Each row below uses the same 24 inputs with a 50 ms deadline from submission through verified output.

| Synthetic trace | Correct by 50 ms | Correct later | Failed | Queue p95, admitted | Queue p95, correct | End-to-end p95, correct |
|---|---:|---:|---:|---:|---:|---:|
| Alone | 24/24 | 0 | 0 | 8 ms (24) | 8 ms (24) | 45 ms (24) |
| Mixed | 20/24 | 1 | 3 | 60 ms (23) | 4 ms (21) | 30 ms (21) |

The mixed run drops a wrong answer, a timeout and a request never admitted from its correct-only percentile. Its one late correct answer falls above the nearest-rank p95. Counting all submitted cases exposes all four misses.

For your own records, call `paired(alone, mixed, expected, deadline)`. Supply a map of case IDs to expected output strings. Each trace needs one final row per original case in submission order with `case`, `result`, `submit`, `admit`, `run` and `verified`. Use integer milliseconds on one monotonic clock per trace and null for stages never reached. Include failures with a null result or the wrong output. Keep the first submission, admission and run start across retries. A result counts on time if it is correct and verified at or before the original deadline.

Match relative submission times, image, size and warm state. The checker rejects changed arrival schedules, missing or duplicate cases and inverted times. A difference cannot establish the cause of a slowdown.

Agent prompt: Explain why the mixed trace has a lower correct-only p95 even though fewer requests met the deadline.

Use `by_customer(alone, mixed, expected, owners, deadline)` with a trusted case-to-customer map from submission. In the mixed trace A meets 20/20 deadlines and B meets 0/4. Only one of B's requests returns a correct answer (90 ms). The tests move the four misses to A and show that all pool metrics stay identical while B now meets 4/4. Preserve the original owner across retries.

The separate one-hour model uses [Floo compute rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing). For 12 tests five minutes apart, allow 10 seconds each including startup at one full vCPU, 512 MiB. Bill 5 or 290 seconds per gap at the 0.25 vCPU floor and no VM compute while detached. A separate 512 MiB worker runs at 0.25 vCPU for 240 seconds and spends the other 3,360 seconds on memory standby. The trace and the model use different workloads.

| Warm per gap | VM credits | Worker credits | Total compute credits |
|---|---:|---:|---:|
| 5 s | 0.0020625 | 0.00825 | 0.0103125 |
| 290 s | 0.019875 | 0.00825 | 0.028125 |

These are assumed billed seconds. Exclude background jobs, app, storage, remote models and plan fees. A slot left free by your dispatcher promises no particular startup time.
