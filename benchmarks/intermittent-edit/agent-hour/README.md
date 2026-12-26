# What does one hour of coding-agent work cost at 10% CPU?

Use a Floo Agent Computer when a job needs a private VM for tests, ordinary file edits between them and no live process during model waits. In this trace the project VM can be off for 3,180 seconds. The separate controller, retained files and model calls have their own costs.

Run from the repository root with Python 3.10 or later. No network calls, keys or third-party packages.

```bash
cd benchmarks/intermittent-edit/agent-hour
python3 hour.py
python3 -m unittest -q test_hour
```

Expect 11 passing tests and the following report.

```text
Local: 12 saved revisions, 36 cases passed. Modeled clock and charges:
seconds cpu=720 tests=360 warm=60 detached=3180 sprite=1080 e2b_edit_to_end=1800
floo_credits test_vm=0.0163750 cpu=0.0093750 memory=0.0070000 lite=0.0076500 with_lite=0.0240250 always_attached=0.0892500 steady_cpu=0.0825000
usd_per_session upstash_active=0.0200000 upstash_fixed=0.0111000 sprite=0.0339500 e2b_running=0.1656000 e2b_window=0.0828000
sprite_break_even_gib_at_one_dollar_per_credit 1.3219
month sessions=1 storage_credits=0.0334000 other_credits=0.0000000 floo_credits=0.0574250 pro_usd=25.0000000 pro_usd_per_pass=25.0000000 remote_model_usd=unknown pro_plus_model_usd=unknown
```

## Which parts are real?

[The program](hour.py) writes twelve shipping-rule revisions to one temporary directory. Each new Python interpreter checks the amount just below, at and above that revision's threshold. It checks the previous file before replacing it. The report stops on a wrong output, stale source or changed test. [The tests](test_hour.py) check the arithmetic independently.

**All times, resource usage and charges are modeled.** No provider runs the job. The clock advances without sleeping. No file size, CPU use, host startup, latency, bill or model inference is measured. The file retention example is an input to the calculator.

```bash
python3 hour.py --json
python3 hour.py --sprite-gib 1
python3 hour.py --edit 240 --warm 0
python3 hour.py --sessions 1000 --other 4 --inference 50 --json
```

Use `--json` for every edit time, test interval, file digest, result and unrounded cost component. `--edit` moves every write within its cycle. A write at second 240 shares the command's wake period. `--warm` changes the Floo warm window. The month calculation repeats a successful hour. It makes no throughput prediction.

## How can the same average CPU yield three bills?

Model one retained checkout, two vCPUs and 4 GiB. At each five-minute interval write a small file at second 120. Run both CPUs at full use from second 240 through second 270, exclusive. Keep inference outside the VM. Assume no other CPU, open connections or background work. Twelve tests × 30 seconds × two cores = 720 CPU-seconds. Across 7,200 available core-seconds that is 10%.

[Floo](https://getfloo.com/docs/guides/sandbox-sizes#pricing) charges 0.045 credits per vCPU-hour with 0.5 vCPU held on this size, plus 0.015 per attached GiB-hour. [Ordinary workspace file writes](https://getfloo.com/docs/guides/sandbox-files#which-calls-need-a-machine) can leave the test VM detached. Tests run in a [Firecracker microVM](https://getfloo.com/blog/where-agent-sandboxes-run). Stopping it loses process memory. Only the disk has to persist here.

| Floo case | CPU credits | Memory credits | Total VM credits |
|---|---:|---:|---:|
| Twelve bursts, five warm seconds each | 0.009375 | 0.007 | 0.016375 |
| Same bursts, attached all hour | 0.02925 | 0.060 | 0.08925 |
| Different workload, steady 0.2 vCPU all hour | 0.0225 | 0.060 | 0.0825 |

In the first row, bill 360 seconds at 0.15 credits/hour and 60 seconds at 0.0825. In the second row 3,240 idle seconds incur the floor. In the third the floor applies throughout. Startup, shutdown and resume overhead are assumed zero. Replace these durations with actual attached intervals before budgeting.

## Compare the same hour

List prices checked December 25, 2026. Compare execution only, with an existing external controller. Use $1 per **extra** subscription credit for marginal Floo comparisons. The table does not price a new account. A vendor's 4 GB label and a 4 GiB allocation are different units. A metered working set is also different from a reservation.

| Configuration | Billing assumption | Modeled usage |
|---|---|---:|
| Floo 2 vCPU, 4 GiB | Burst row above | 0.016375 credits |
| [Upstash Box Small](https://upstash.com/pricing/box), 2 vCPU, 4 GB | 0.2 active CPU-hours × $0.10, before free allowance | $0.0200 |
| Upstash Small Keep Alive | One hour of existence at the fixed price, storage included | $0.0111 |
| [Fly Sprite](https://fly.io/pricing/) | 0.2 CPU-hours × $0.0385 + 4 actual GiB × 0.3 awake hours × $0.021875 | $0.033950 |
| [E2B](https://e2b.dev/pricing), 2 vCPU, 4 GiB | $0.000028 CPU + $0.000018 memory per running second for 3,600 seconds | $0.165600 |
| E2B with explicit pauses | Resume at each edit, pause immediately after the test, 12 × 150 running seconds | $0.082800 |

- [Upstash describes an isolated container](https://upstash.com/docs/box/overall/security). Its [fixed option requires a paid plan](https://upstash.com/docs/box/overall/keep-alive). Compare it for this one-hour lifetime if a container suffices. Keeping it longer continues the fixed charge. Standard storage costs $0.10/GB-month outside allowances. The free plan lists five CPU-hours per month. Check eligibility before estimating cash spend.
- [Fly's default idle timer](https://docs.fly.io/sprites/concepts/lifecycle) gives each file write 30 awake seconds and each test 30 busy plus 30 idle seconds. A Sprite is a hardware-isolated VM. At 1 actual GiB while awake its compute is $0.0142625. At $1 per extra Floo credit the crossover is about 1.322 actual GiB. Add $0.000683/GiB-hour for hot data while awake and $0.000027/GiB-hour for retained cold data.
- [E2B uses Firecracker](https://e2b.dev/resources/firecracker-vs-gvisor-for-ai-agent-sandboxes). A supported file call can wake a [memory-paused sandbox with auto-resume](https://docs.e2b.dev/sandbox/auto-resume). The shorter row assumes deliberate pause and resume, with no transition overhead. Hobby has a one-hour session limit and 10 GiB of included disk. Allow for setup and account limits. Check snapshot, retention and transfer terms separately.

## What does the project pay?

- A [Lite worker](https://getfloo.com/docs/guides/sandbox-workers) calling a remote model uses 512 MiB for the hour and one vCPU for 12 seconds in this example. It stays on memory standby for the other 3,588 seconds. That adds 0.007650 credits to the test VM. If your app already runs the loop, replace this line with its incremental cost. The worker and child together need three available vCPUs while active.
- The default month includes one successful hour plus **one GiB-month** of retained workspace files at 0.0334 credits. Adjust total storage with `--gib-months`. Use actual retained bytes, even when the requested size has a 16 GiB disk.
- [Paid Pro](https://getfloo.com/pricing) is $25/month including 25 credits. Starter's [one-vCPU limit](https://getfloo.com/docs/guides/sandbox-limits#vcpus-at-once-by-plan) rules out this shape. The calculator uses a dedicated Pro subscription and $1 per extra credit. Trial, wallet packs, discounts and taxes are outside the model. One successful hour plus worker and storage uses 0.057425 credits and still yields a $25 month.
- Set `--other` to the month's remaining Floo credits consumed by retries, initialization, transfers, file operations, app or database usage and other charges. The per-pass column divides the full modeled subscription by accepted sessions. Allocate unrelated work separately on shared accounts. `--inference` adds monthly external model spend in USD. Omitting it leaves the combined total unknown.

Agent prompt: Run the trace. Check that every revision passed. Hold 720 CPU-seconds constant, explain the difference between the three VM totals, then move the edit to second 240 and identify which comparisons change.

## Who hosts the loop between test runs?

Choose a [Floo Lite worker and a child Agent Computer](https://getfloo.com/docs/guides/sandbox-workers) when the agent needs to keep its own state while tests run in a separate VM. The worker makes remote model calls. The child keeps the files between tests. A detached VM loses its processes, and ending the worker ends the child.

From this directory, run the [resident controller replay](resident.py) with Python 3.10+.

```bash
python3 resident.py
python3 resident.py --worker-seconds 70
python3 -m unittest -q test_hour test_resident
```

Expect 17 tests. The replay writes twelve real revisions in a temporary directory. Fresh Python processes check three threshold cases on each selected revision. The four schedules finish with the same source digest and the same passing revision 12. Only the last schedule tests every revision. One schedule discards the last result, rechecks the files and repeats the read-only test once. A changed input stops that retry. Avoid repeating commands with side effects after an ambiguous response.

The clock and provider charges below are modeled at December 26, 2026 list rates. Assume one hour of hosted control, one edit every five minutes, inference elsewhere and no external controller to wake a paused process. Give every test 30 seconds at two full vCPUs. Allow five warm seconds after each attempt, including the lost result. In each five-minute cycle, edit at second 120 and start any scheduled test at second 150. A retry starts at second 225, after the first warm window. Assume no startup or transition overhead.

| Revisions tested | Attempts | Floo Lite + child credits | Upstash Small Keep Alive USD | E2B running USD |
|---|---:|---:|---:|---:|
| 12 only | 1 | 0.00901458 | 0.0111 | 0.1656 |
| 6 and 12 | 2 | 0.01037917 | 0.0111 | 0.1656 |
| 6 and 12, last result lost | 3 | 0.01174375 | 0.0111 | 0.1656 |
| Every revision | 12 | 0.02402500 | 0.0111 | 0.1656 |

- [Floo rates](https://getfloo.com/pricing) value extra subscription credits at $1 each. Lite holds 512 MiB for the hour and uses one CPU for 12 seconds, for 0.007650 credits. Each 4 GiB child attempt adds `(30 × 0.15 + 5 × 0.0825) / 3600` credits at the [busy and warm rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing). Try `--warm 0` through `--warm 30`. With two tests, increasing worker CPU from 69 to 70 seconds crosses the fixed container price. Pro costs $25 with 25 credits included. Budget three simultaneous vCPUs. Starter cannot fit this pair.
- [Upstash Small Keep Alive](https://upstash.com/pricing/box) runs the loop and tests together in one [container](https://upstash.com/docs/box/overall/security) with 2 vCPUs and 4 GB. It [requires a paid plan](https://upstash.com/docs/box/overall/keep-alive) and bills the time it exists, including storage. The standard active-CPU option above can freeze on idle.
- [E2B](https://e2b.dev/pricing) keeps the loop and tests in a single running 2-vCPU, 4-GiB sandbox for `3600 × ($0.000028 + $0.000018)`. Allow for the session limit and setup. With an external caller, [pause and resume](https://docs.e2b.dev/sandbox/persistence) can preserve memory and change the comparison.

The two shared environments assume trusted tests and enough room for both programs within their stated memory units. They provide no separate child boundary in this configuration. Count setup, transfers, file operations, separately billed storage, plan minimums, allowances and model calls before predicting a bill. No hosted execution, latency, isolation or billing measurement is part of the replay.
