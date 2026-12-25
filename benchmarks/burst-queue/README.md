# What will 100 short agent jobs cost if some fail?

Budget one small Floo VM per test attempt. Reserve capacity for other attached machines, including any Lite workers that call a remote model. The app queues excess work. The model provider runs inference.

## Run offline

Use Git and Python 3.10 or later. These commands simulate a queue in memory. They start no VMs.

```sh
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
python3 benchmarks/burst-queue/plan.py
python3 benchmarks/burst-queue/plan.py --reserved 16 --warm 5 --fail-first 1
python3 benchmarks/burst-queue/plan.py --fail-first 20 --no-retry
python3 benchmarks/burst-queue/plan.py --jobs 1000 --seconds 120 --limit 1 --warm 5 --fail-first 20
python3 -m unittest discover -s benchmarks/burst-queue
```

| Scenario | Attempts | Successes | Last result | Last slot released | Test VM credits | Credits per success |
|---|---:|---:|---:|---:|---:|---:|
| 64 slots, five minutes each | 100 | 100 | 600 s | 600 s | 0.4375 | 0.004375 |
| 48 free, 5 s warm, one retry | 101 | 100 | 910 s | 915 s | 0.444505208 | 0.004445052083 |
| 20 fail, no retries | 100 | 80 | 600 s | 600 s | 0.4375 | 0.00546875 |
| 1 slot, two minutes each, 5 s warm, 20 retries | 1,020 | 1,000 | 127,495 s | 127,500 s | 1.8115625 | 0.0018115625 |

If the 100 jobs must all finish within five minutes, 64 slots cannot meet that deadline. Check [Floo plan limits](https://getfloo.com/docs/guides/sandbox-limits) and available capacity before choosing a batch size. Even a limit of 100 does not guarantee immediate starts.

## Change the assumptions

The queue starts full. Each attempt uses 512 MiB and one slot until release. Set `--limit` to the org vCPU limit and `--reserved` to other attached vCPUs. Both stay fixed for this simulation. Failed attempts run their full duration. A retry goes to the back of the queue after its predecessor releases the slot. Every retry succeeds in this fixture. If nothing succeeds, the unit cost is null.

The [Floo pricing schedule](https://getfloo.com/pricing#pricing-schedule) uses credits per hour. For every attempt, multiply active seconds by `0.045 × max(0.25, cpu) + 0.015 × 0.5`. Add warm seconds times `0.045 × 0.25 + 0.015 × 0.5`. Divide by 3,600. The default is one full vCPU during the command. Try `--cpu 0.25` for the floor.

Include startup in the active duration if you have measured it. The defaults assume zero startup and no warm tail. Add worker charges, storage, model calls and monthly plan costs separately. Compare against settled usage before using the estimates in a quote. This example measures no provider latency or cost.

## Agent prompt

> Run the four scenarios. Hold the workload fixed and change the reserved vCPUs from 0 to 16. Show the queue delay, test VM credits and failed attempts separately. Use no credentials.

## Is a shorter warm window cheaper between tests?

Run these commands from the checkout root. Compare two full-CPU tests of 30 seconds each with a 60-second gap. A small VM uses 0.0525 credits per full-CPU hour and 0.01875 per idle hour at the [published floor](https://getfloo.com/docs/guides/sandbox-sizes#pricing).

```sh
python3 benchmarks/burst-queue/gap.py
python3 benchmarks/burst-queue/gap.py --extra 20
python3 benchmarks/burst-queue/gap.py --short-passes 82
python3 benchmarks/burst-queue/gap.py --worker 0.00022
python3 -m unittest discover -s benchmarks/burst-queue
```

One policy stays attached through the gap. The other stays warm for five seconds and detaches. With five extra full-CPU seconds after detachment and all 100 attempts passing, the short window costs 0.000973958333 modeled credits per pass. Staying attached costs 0.0011875.

| Change one assumption | Lower modeled cost per pass |
|---|---|
| Add 20 full-CPU seconds instead of five | Stay attached |
| Only 82 of 100 short-window attempts pass | Stay attached |
| Add 0.00022 worker credits per detached attempt | Stay attached |

Use `--gap` and `--warm` for durations in seconds. Set `--extra` to additional billed full-CPU seconds, such as rebuilding state. Elapsed restart latency can differ from billed compute. If the gap ends while warm, the model adds no restart work. Set `--worker` only for incremental worker credits during recovery. The default is zero.

Each attempt runs both tests, including failures, and terminates immediately after the second test. `--kept-passes` and `--short-passes` count successful outcomes in 100 attempts each. The calculator withholds a comparison if either has no successes. Include common worker charges, model calls, storage and plan costs in a full budget, especially when pass counts differ. All timings and success rates here are synthetic. A job that needs live process state must first pass a continuity test.

## Which paid Floo plan covers a four-hour batch?

Choose paid Pro in this model. All 1,000 small jobs arrive together. Each attempt takes 120 full-CPU seconds plus five warm seconds before slot release. Twenty fail on the first attempt and pass on a single retry. The app accepts a job's result as soon as its command finishes.

Run the [deadline calculator](deadline.py) from the checkout root.

```sh
python3 benchmarks/burst-queue/deadline.py
python3 benchmarks/burst-queue/deadline.py --deadline 129600
python3 benchmarks/burst-queue/deadline.py --reserved 8
python3 benchmarks/burst-queue/deadline.py --jobs 100 --seconds 300 --fail-first 0 --deadline 600
python3 -m unittest discover -s benchmarks/burst-queue -p test_deadline.py -v
```

Expect `Pro`, `Starter`, `Team` and `null` for `lowest_covered_plan`, then five passing tests.

| Default workload | Monthly plan | Included credits | Small slots | Final result |
|---|---:|---:|---:|---:|
| Starter | $4 | 4 | 1 | 35 h 24 min 55 s |
| Paid Pro | $25 | 25 | 16 | 2 h 13 min 15 s |
| Team | $250 | 250 | 64 | 33 min 15 s |

All three use 1.8115625 modeled test VM credits. The plan floor and available slots differ. With eight vCPUs reserved for other work, Pro needs 4 h 26 min 35 s. The last example queues 100 five-minute jobs. Even Team takes 605 seconds with the five-second warm tail. No listed plan meets that ten-minute deadline.

The [Floo schedule](https://getfloo.com/pricing) supplies subscription prices, credits and limits. The calculator assumes one builder, one app, unused monthly credits and small 512 MiB machines. It compares recurring paid plans with enough included credits and a timely last result. It excludes trials, custom contracts and additional credit purchases. Use whole seconds. Keep each attempt within an hour including warm time.

The model assumes immediate starts and a full vCPU during execution. Use measured durations and include setup before making a capacity commitment. It reserves slots without billing for other workers. Deduct other usage from available credits and budget separately for workers, storage and remote inference. No model or VM runs here.

> Agent prompt: vary the deadline while holding the test work fixed. Show when Pro stops fitting and why the test VM credits stay constant.

[Time ten static builds and verify the edited pages](site-build/). The caller checks the actual HTML and withholds the bundle if one process returns stale bytes.

## How long until all 100 Python results are correct?

From the repository root, use Python 3.10 or later. The first two commands simulate a burst. The third runs the CPU workload locally in 100 fresh directories, four processes at a time. It can take a few minutes. No provider calls.

```bash
python3 benchmarks/burst-queue/burst.py --profile cold
python3 benchmarks/burst-queue/burst.py --profile cached
python3 benchmarks/burst-queue/burst.py --profile local
python3 -m unittest discover -s benchmarks/burst-queue -p test_burst.py -v
```

Expect 100 correct results in each run and eight passing tests. Append `--save events.json` to one run to save the summary and attempt records to a new file. Use a new name for each run. With `--no-retry` the simulator exits 1 with 96 correct, missing IDs 0 through 3 and `last_correct_ms: null`.

### Keep the input fixed

[task.py](task.py) sums 3,000 synthetic rows and runs 2,500,000 chained SHA-256 rounds per ID. The [expected outputs](expected.json) contain each ID, row count, sum and first 24 hexadecimal digest characters. The first 24 match the [affiliated Perceptron Papers archive](https://github.com/perceptron-papers/floo-sandbox-fan-out-bench-24-tasks-sequential-vs-processes-vs-spawn/blob/216ba8e010fb332476366ed05629cfe79f7b353c/results.json). The SHA-256 of the task and expected file bytes identifies this workload snapshot. It is separate from any provider image or memory snapshot.

The local run launches the same interpreter with isolated Python settings and a new working directory per ID. Each worker must create a marker exclusively. Directory checks cannot establish VM isolation. Local timing includes interpreter startup and output verification. Local runs have no price or retry model.

### Read the clock

All 100 jobs arrive at time zero. Admission means the scheduler dispatches an attempt. In the local run that is when a launcher takes a job. Queue time covers every attempt, including a rejection. Service time covers only the successful attempts. Arrival to correct output includes the initial wait and any failed attempts and retries. Last release includes the final warm tail or local cleanup. A partial batch has no last-correct time.

The [simulator](burst.py) uses 16 slots. It injects a 50 ms capacity denial, a timeout, a process failure and an incorrect digest. Each goes to the back of the queue once. A denied attempt takes no VM time in this model. Startup takes 600 ms cold or 100 ms with a cached image. Both start with clean files. Execution takes 1,000 ms plus the ID, or 3,000 ms on timeout. Every admitted VM holds its slot for another second after the result.

| Simulated profile | Attempts | Arrival p50 | Arrival p95 | Last correct | Last release |
|---|---:|---:|---:|---:|---:|
| Cold | 104 | 9,517 ms | 17,472 ms | 17,558 ms | 18,558 ms |
| Cached image | 104 | 7,517 ms | 13,972 ms | 14,058 ms | 15,058 ms |

Percentiles use nearest rank on 100 correct IDs in each row. Both rows use invented durations. Try `--slots 48` or `--slots 64` to change admission capacity. The simulation assumes no separate creation rate limit.

### Price attempts separately

The cold model uses 171.755 busy and 103 warm seconds in aggregate. Assume the same times for one vCPU and 512 MiB on each provider. [Floo](https://getfloo.com/pricing) uses 0.0525 credits per busy hour and 0.01875 at the idle CPU floor. [E2B](https://e2b.dev/pricing) uses $0.00001625 per running second. [Modal](https://modal.com/docs/guide/sandbox-resources) requests 0.5 physical cores and 512 MiB with no burst, or $0.000023045 per second at the [published rates](https://modal.com/pricing). Divide the full attempt cost by correct IDs. A zero denominator returns null. Add controller, plan, storage, transfer and model charges separately.

### Reproduce on a provider

Pin this commit, interpreter, region, VM size, dependency image and input snapshot. Use the same client concurrency, timeout, retry budget and admission policy. Report the provider's capacity and creation rate. Separate clean starts, cached images and restored live processes. Record the origin of any prewarmed capacity and its cost.

Use one monotonic client clock. Record arrival, dispatch, provider acceptance or rejection, first command output, verified return and release separately. Verify the result against the trusted expected row outside the worker. Retain failed IDs, all billable attempt IDs and settled costs. Report nearest-rank p50, p95, maximum, denominator and final completion for each run. Publish repeated runs separately. The synthetic event stream cannot establish hosted performance.

> Agent prompt: Run the cold profile with and without retries. Explain why 96 correct outputs do not qualify as completion, identify the last correct ID in a saved complete run and reconcile busy and warm seconds.

## Does saving four slots prevent an interactive queue?

A batch can consume the available create requests while slots remain free. Try both limits with Python 3.10 or newer from the repository root.

```bash
python3 benchmarks/burst-queue/interactive.py
python3 -m unittest discover -s benchmarks/burst-queue -p test_interactive.py -v
```

Expect six JSON lines and six passing tests. The [replay](interactive.py) starts 104 local Python processes, up to four at once, in separate temporary directories. Each process creates its own marker and hashes its assigned input. The coordinator checks every digest. Local processes share the host. This checks file hygiene, without testing hosted isolation or performance.

The six scenarios reuse those digests on a **simulated clock**. All 100 batch jobs arrive at zero. Four interactive users arrive together at either 1.60 or 1.90 seconds, before batch admission on that tick. Of 64 slots, eight are already occupied. One bucket starts with 20 create tokens and refills at 20 per second. Every create uses one. The dispatcher checks every 50 ms and serves interactive users first. Each admitted job returns a handle after 100 ms, a verified result after three seconds and releases its slot after four seconds. These are invented inputs for comparing policies.

| Reserved for users | Longest queue at 1.60 s | Longest queue at 1.90 s | Last correct batch result |
| --- | ---: | ---: | ---: |
| Nothing | 150 ms | 2,100 ms | 8.40 s |
| Four slots | 150 ms | 0 ms | 8.60 s |
| Four slots and four tokens | 0 ms | 0 ms | 8.80 s |

At 1.60 seconds there is only one token left without a token reserve. At 1.90 seconds all 56 slots can be occupied without a slot reserve. Even with zero queue time each user still waits three simulated seconds for the correct output. The checks also withhold completion if a superseded attempt returns a correct digest while the current result is invalid or a different job is missing.

## Check a historical first-command sample

The [December 20, 2026 job](https://github.com/pdonohoe02/floo-computesdk-bench/actions/runs/50568324542/job/156034181011) used [100 iterations with concurrency 100](https://github.com/pdonohoe02/floo-computesdk-bench/blob/0a8c711b2398ea5eb83258d3d4bbc61b0939739b/.github/workflows/floo-suite.yml#L51) and the packaged Floo Node SDK 0.7.5. This is a Floo-run sample. The [task](https://github.com/pdonohoe02/floo-computesdk-bench/blob/0a8c711b2398ea5eb83258d3d4bbc61b0939739b/benchmarks/sandbox/tti.bench.ts#L79-L120) added creation time and time to successful `node -v` completion. It excludes cleanup. It did not check Python outputs, a common batch deadline or interactive arrival during load. The archive does not establish that every machine was cold.

While the [run artifact](https://github.com/pdonohoe02/floo-computesdk-bench/actions/runs/50568324542/artifacts/17342615477) is available, download its original ZIP as `floo-suite-tti-burst100.zip` into the repository root. GitHub may require sign-in. The optional [reader](historical.py) checks the archive SHA-256 and reads only task measurements without extracting any files.

```bash
python3 benchmarks/burst-queue/historical.py floo-suite-tti-burst100.zip
```

All 100 task IDs succeeded. The median of the two middle values was 3,026.860 ms. Nearest-rank p50 was 3,023.579 ms, p95 was 3,490.476 ms and the maximum was 3,767.935 ms. These are per-task observations from one run. For a new test, time user arrival through verified Python output separately for fresh starts, unused prewarmed environments and reused sessions.

## Why throttle creates when there are free slots?

Run from the repository root with Python 3.10 or later. This [virtual clock](pace.py) calls no provider and reuses the 100 trusted output rows from the burst example.

```bash
python3 benchmarks/burst-queue/pace.py
python3 -m unittest discover -s benchmarks/burst-queue -p test_pace.py -v
```

Expect 100 correct results, 100 requests, a modeled last result at 20,899 ms and nine passing tests. Run each variation separately. Incomplete batches exit 1. Append `--save example.json` to capture events in a new file.

| Arguments after pace.py | Requests | Correct by 25 s | What happened |
|---|---:|---:|---|
| Defaults | 100 | 100 | One dispatch every 200 ms |
| `--unpaced` | 285 | 15 | 270 definitive rejections across all requests |
| `--slots 4` | 51 | 48 | Three late results, 49 jobs never sent |
| `--unknown` | 100 | 99 | One create remains unresolved, no final unit cost |

All jobs arrive together. The hypothetical server bucket starts with five tokens, refills continuously at five per second and holds at most five. A separate client gate holds up to 16 slots. The default client spaces requests without using an initial burst. These assumptions do not describe a particular provider's limiter.

Only a known refusal before admission gets a retry. Each logical job has at most three requests. Its next eligible time is a simulated one-second Retry-After plus 0 to 100 ms of seeded jitter. Try `--unpaced --no-hint` for exponential backoff starting at 250 ms and capped at four seconds before jitter. This models integer delay-seconds only. Another limiter, SDK retry policy, seed or queue order can change the outcome.

For job 4 the coordinator loses the create reply. By default the model recovers the same ID after 250 ms and starts work once. With `--unknown` it reserves that slot until the deadline and sends no replacement. A recovered ID alone cannot tell you whether a command already ran. This fixture sends the command only after recovery.

The model checks each output against the fixed task row. Execution takes 1,000 ms plus the task ID. Every known VM holds its slot for another 1,000 ms. A result after the deadline still counts for usage. The [Floo estimate](https://getfloo.com/pricing#pricing-schedule) uses 0.0525 credits per busy hour and 0.01875 per warm hour for one small VM. Only confirmed pre-admission rejections have zero VM cost by assumption. Unknown work stays unresolved. Count known IDs once and reconcile actual usage separately, including controllers, plan, storage, startup, transfer and model calls.

### Check the Python SDK offline

With uv installed, run this from the repository root. Package setup can download Python and the pinned wheel. The check intercepts transport before any SDK request can reach a service.

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.5.5 python benchmarks/burst-queue/sdk_create.py
```

[The check](sdk_create.py) injects a 429 with Retry-After, a lost create reply followed by a successful name lookup, and a command capacity refusal. Expect one request and a generic Error for that 429 without a retry_after or headers attribute. The lost reply raises ConnectionError. Looking up the active name recovers the ID without another create. The final case raises ResourceExhaustedError. Internal transport helpers are test seams only. These observations cover the simulated inputs and SDK version shown.

> Agent prompt: Compare paced and unpaced requests. Explain when a retry is allowed, identify the unresolved job and show why a late result is excluded from success while its VM remains in the ledger.

## How can an app retry one of ten evaluations?

Let the app keep the accepted results. Give each attempt a separate workspace. This [offline example](sdk_batch.py) waits for a ready decision, submits ten fixed tasks in groups of up to three and rejects a wrong answer from task 7 even though the command exited zero. It closes all the simulated sandboxes and reopens the app’s SQLite file. Only task 7 needs another attempt. A third dispatch finds no remaining work.

Use Git and uv in an empty directory. The initial install fetches [floo-sandbox 0.5.5](https://pypi.org/project/floo-sandbox/0.5.5/). No provider credentials or hosted jobs are needed.

```bash
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
uv run --no-project --python 3.12 --with floo-sandbox==0.5.5 python benchmarks/burst-queue/sdk_batch.py
uv run --no-project --python 3.12 --with floo-sandbox==0.5.5 python -m unittest discover -s benchmarks/burst-queue -p check_sdk_batch.py -v
```

Expect seven passing tests and these lines.

```text
waiting: 0 creates; first pass: 9/10 accepted; pending: 7
retry: 7 only; final: 10/10 accepted; total: 355; 11 creates, 11 terminations
```

- **Before execution.** The [tests](check_sdk_batch.py) inspect the actual SDK messages before transport. Each request asks for one vCPU, 512 MiB, blocked outbound networking and a 120-second lifetime. The fixture rejects unapproved options, including an extra environment variable. These are application checks. It never tests enforcement on a hosted VM.
- **During execution.** The mock answers SDK calls and runs only the fixed Python arithmetic in a temporary directory with an empty environment. It allows at most three open handles in the example. Processes run sequentially. This gives no startup or parallel speed measurement. Never pass user code to the local subprocess.
- **After execution.** The caller checks the task number, exact total and exit status and keeps the answer key outside the job input. A primary key prevents duplicate grades. Only a pure calculation can retry this way. Reconcile external writes separately.

The ledger assumes one fixed batch and one dispatcher. For a deployed app, authenticate the caller, key results by owner, batch, revision and task, and use [shared Postgres and a worker lease](https://getfloo.com/docs/guides/send-http-tasks-to-a-python-worker). Use [one sandbox per customer job](https://getfloo.com/docs/guides/sandbox-network#how-do-i-run-code-submitted-by-a-customer) and set a deadline for the whole batch.

> Agent prompt: Run the example and seven tests. Trace which fields the SDK sends, why task 7 is the only retry and which protections require a real hosted check.
