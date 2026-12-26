# What did a passing coding-agent repair cost?

Check the [two published Click sessions](https://getfloo.com/blog/what-does-an-agent-sandbox-charge-for) and reconcile a separate example of a settled batch. Python 3.10 or later runs both checks offline. No SDK, keys or hosted compute.

```bash
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples/benchmarks/intermittent-edit/repair-cost
python3 audit.py
python3 audit.py --batch example-export.json example-batch.json
python3 -m unittest -v test_audit
```

## What the two historical sessions show

The [pinned input](opencode-click-costs.json) is a byte-for-byte copy of [Floo’s public data](https://getfloo.com/examples/sandbox-agents/opencode-click-costs.json). The script checks the file digest and recomputes all four floors and percentages before rounding. It does not rerun OpenCode or the hidden tests.

| Worker | Tests passed | Org Sandboxes change | 2 GiB attached model | 512 MiB attached model |
|---|---:|---:|---:|---:|
| 2 GiB, Nov 30 | 34/34 | $0.002732420 | $0.005767985417 | $0.002059994792 |
| 512 MiB, Dec 6 | 34/34 | $0.001033720 | $0.005418379167 | $0.001935135417 |

Each row represents one session. For the first run, a 512 MiB VM at its CPU floor would cost less than the observed org change if the job fit. Neither always-attached configuration ran as a control. The model holds the VM at the CPU floor for the whole session. It uses the rates recorded with these examples and excludes model tokens.

The [billing export](https://getfloo.com/docs/cli/billing#sandboxes) groups usage from before December 7, 2026 under unallocated. These org windows cannot identify the exact charge for one repair. Passing 34 checks means one successful repair, never 34 billable jobs.

## How to check an isolated batch

The two example files contain synthetic values in the fields the reader uses. The worker and four attempts cost $0.0075 together. The batch owns another $0.0005 of unallocated usage. Two of three unique tasks passed. Expect `USD 0.004000000 per pass` and 12 passing tests. The failed attempt, retry and failed task all remain in the numerator.

To check existing records, keep both files private and outside this repository.

1. Use an unfiltered, settled USD export from `floo billing sandboxes` with fixed `--since`, `--until` and `--json` for one complete batch starting on or after December 7, 2026. Include setup through cleanup. Recheck if late usage arrives.
2. Copy the exact period boundaries into a manifest shaped like [example-batch.json](example-batch.json). Set `exclusive_window` to true only after confirming the entire ledger window, including shared storage and worker usage, belongs to this batch. A shared org window needs a separate allocation policy.
3. List each worker ID once. Use one metered sandbox per attempt, a stable task ID across retries and a Boolean outcome from your own verifier. This check requires an exact ID match and will stop on missing rows. Investigate an unmetered attempt separately.
4. Set `EXPORT` and `MANIFEST` to the absolute paths of your two files. From this directory run `python3 audit.py --batch "$EXPORT" "$MANIFEST"`. No files are uploaded. A late correction replaces the earlier calculation.

The check reconciles the supplied totals within $0.000000001 and counts each task with at least one accepted attempt once. It cannot verify the completeness of the window or the customer's test verdicts. It reports only sandbox usage. Price model inference, app hosting, plan fees and included credits separately.

## Who pays when two jobs share the same app?

Use the same directory and Python 3.10 or later. These two synthetic snapshots cover the same hour. The second includes a late charge for a failed attempt. A teammate's job shares the app and task tag. The failed attempt has lost its app metadata.

```bash
python3 shared.py shared-batch.json shared-current.json --previous shared-prior.json
python3 -m unittest -v test_shared
```

```text
USD tracked 0.0060 | other IDs 0.0040 | unallocated 0.0005 | org 0.0105
2/2 accepted | tracked USD 0.003000000 per pass
Change in tracked USD +0.0005 | replace prior report
```

The coordinator recorded the IDs of one worker dedicated to this batch and three attempts. The failed attempt and its retry count toward one accepted repair. Keep other IDs and unallocated usage outside the tracked subtotal. The example assigns no price to inference, app hosting, plan fees or credits.

For your own records, use private files outside the checkout. Confirm both exports came from the same org and supply them in capture order. The export cannot establish ownership, ordering or whether every attempt made it into your manifest.

1. Save every worker and attempt ID from your coordinator with its job and verdict. Use a new ID for each attempt. Resolve a missing ID before reporting. Tags and app names can match another job.
2. Export the [whole org window](https://getfloo.com/docs/cli/billing#sandboxes) with explicit `--since` and `--until`. Without an end time, every read opens a window ending now. Wait until `data.status` is `settled`. Reuse those exact bounds on the next read.
3. Copy the shape of [shared-batch.json](shared-batch.json). Keep all tracked IDs in one app. The check trusts the coordinator when the app ID is missing from a row and refuses a conflicting app ID. Exclude workers shared with other jobs unless you have a separate allocation rule.
4. Replace the sample paths with your manifest and latest export. Omit `--previous` on the first read. If a later snapshot changes the total, replace the prior report for that window. The tool reads local files and prints totals only.

Agent prompt: Explain why adding both reports inflates cost, then remove the failed attempt's row and confirm the tool refuses to report a lower cost.

## What if the same test VM appears in two exports?

From this directory, use Python 3.10 or later. The files under `hourly/` contain synthetic totals for one worker and one test VM. The coordinator accepted one repair.

```bash
python3 windows.py hourly/manifest.json hourly/whole.json hourly/early.json hourly/late.json --replace hourly/corrected.json
python3 -m unittest test_audit test_shared test_windows
```

```text
2 adjacent periods match the full export
USD tracked 0.0016125 | other IDs 0 | unallocated 0 | org 0.0016125
1/1 accepted | tracked USD 0.001612500 per pass
```

- The test VM has usage before 11:00 UTC. A later segment begins at 10:59:24 and ends at 11:00:00. Its charge belongs to the export starting at 11:00. The [billing window](https://getfloo.com/docs/cli/billing#sandboxes) includes its start and excludes its end.
- The second half includes a late revision. Omit `--replace hourly/corrected.json` and the stale parts fail the whole-window check. The correction replaces one exact interval. Gaps, duplicate intervals and overlaps require a fresh export.
- Reuse the [shared manifest](hourly/manifest.json) rules above. Pass the manifest, a full export, then two or more adjacent exports from the same org. Confirm their provenance yourself. Keep all inputs private and use settled, unfiltered USD windows. The full window must fit in 93 days.
- The check compares every ID and unallocated usage with the whole window within one nanodollar. Only the whole window counts toward cost per accepted result. Do not split charges by the first and last timestamps or add both the whole and its parts.

## Did the command return the expected response?

Optionally download only the [affiliated Perceptron Papers archive](https://raw.githubusercontent.com/perceptron-papers/floo-think-time-loop-bench-20-edit-test-cycles-keep-warm-0/6b1efde663a55a125ad161daeef1bfef7475e8b5/results.json) with curl. This reads recorded CLI outputs from another workload. It runs no archived code.

```bash
(
  set -e
  trace=$(mktemp)
  trap 'rm -f -- "$trace"' EXIT
  curl -fsSL https://raw.githubusercontent.com/perceptron-papers/floo-think-time-loop-bench-20-edit-test-cycles-keep-warm-0/6b1efde663a55a125ad161daeef1bfef7475e8b5/results.json -o "$trace"
  python3 windows.py hourly/manifest.json hourly/whole.json hourly/early.json hourly/late.json --replace hourly/corrected.json --cycles "$trace"
)
```

The check pins the file digest and verifies 20 CLI return codes, ordered cycle numbers and log counts. Expect `Archive 20/20 responses | CLI calls 10.347 s | loop 67.352 s | billed seconds unknown`. No billing export or VM attachment log accompanies these calls. The hourly totals above are unrelated to this archive.

Agent prompt: Change one boundary by a second. Explain why calculating a partial refund by dividing the overlap by the elapsed time would be unreliable.

## How many seconds was the VM attached after a resize?

This Python 3.10+ replay compares two alternate histories for the same 240-second window. Both have the same first and last timestamps and the same aggregate child usage. The example supplies synthetic intervals, usage and verdicts separately. It never calls Floo.

```bash
python3 resize.py
python3 -m unittest test_resize
```

```text
A: attached 90 s | detached 150 s
B: attached 54 s | detached 186 s
Memory alone permits 36.000 to 144.000 s
Modeled credits: child 0.00075 | worker 0.00080
One pass 0.00155 | same-cost failure then pass 0.00310
```

Seconds below include the start and exclude the end. The VM grows while running. At second 24 the target drops to 512 MiB. The running VM retains 2 GiB until it detaches at second 36. The next VM uses 512 MiB.

| History | First 512 MiB | 2 GiB | Detached | Next 512 MiB |
|---|---|---|---|---|
| A | 0–18 | 18–36 | 36–186 | 186–240 |
| B | 0–6 | 6–36 | 36–222 | 222–240 |

For A, 72 seconds at 0.5 GiB plus 18 at 2 GiB give 72 GiB-seconds. For B, 24 seconds at 0.5 GiB plus 30 at 2 GiB give the same 72 GiB-seconds. The meter total is 0.020 GiB-hours. Dividing by either size alone gives a bound. Recover exact seconds only with complete effective-size and attachment intervals. The check rejects gaps, overlaps and an early downsize that contradicts the meter. Periodic polls leave uncertainty between samples.

### Which part of the wait costs credits?

The [published rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing) are 0.045 credits per vCPU-hour and 0.015 per GiB-hour. These are input assumptions, separate from any actual bill.

- Child VM in either history. Assume 0.010 billed vCPU-hours including warm time, at least the 0.25 vCPU floor while attached and no burst. Add 0.020 GiB-hours. The result is 0.00075 credits.
- Dedicated 512 MiB Lite worker. Assume 96 seconds at 0.25 vCPU and 144 seconds on standby while waiting for remote inference (seconds 36–180). Memory stays allocated throughout, for 0.00080 credits including CPU. The worker and child together require room for both. An app running its own loop would have a different cost.
- One accepted repair takes 0.00155 compute credits. A failed window followed by a second identical 240-second window doubles both worker and child usage for one accepted result. Workspace storage, model tokens, hosting, plan fees and included credits are separate.

Ask your agent to move the effective downsize to second 24. Explain which meter check rejects that history and why neither export alone proves time attached. [Check the SDK requests locally](../../sdk-preflight/#does-my-first-command-clean-up-after-a-failure).

## Can I charge failed attempts to the right customer?

From the repository root with Python 3.10 or later:

```bash
(
  cd benchmarks/intermittent-edit/repair-cost
  python3 jobs.py
  python3 -m unittest -v test_jobs
)
```

Five checks exercise synthetic line items in one settled shared window. A's failure and retry total USD 0.0035, B's attempt USD 0.0015. The worker, unrelated IDs and unallocated storage stay separate. The sample assumes a trusted mapping from globally unique job IDs to customers, one Agent Computer per attempt and at least one accepted task in the batch. It requires exact line totals and stops for rounding differences. Keep workspace storage separate from paused memory. A policy for splitting shared costs is an application decision.

## What if two customers submit job 42?

Use Python 3.10+ from the repository root.

```bash
(
  set -e
  cd benchmarks/intermittent-edit/repair-cost
  python3 dispatch.py
  python3 -m unittest -v test_jobs test_dispatch
)
```

[dispatch.py](dispatch.py) joins saved dispatch records to three attempt IDs after the synthetic export loses all three app IDs, names and tags. The coordinator assigns each job a unique internal ID. The external number is a display label. A retry keeps the same internal ID and customer. Keep the dispatch records in trusted storage outside the job.

```text
A 42 shipping direct USD 0.0035
B 42 discount direct USD 0.0015
worker 0.0010 other 0.0040 unallocated 0.0005
```

Expect 12 tests. The failure stays with A even after reordering both inputs. Missing, duplicate, extra and conflicting records stop reconciliation. The fixture simulates deletion by clearing metadata. It assumes a trusted coordinator and measures no real usage. If the original identity was never saved, flag the amount for reconciliation instead of matching a reused label.

## What if the worker handles overlapping retries?

Run from the repository root with Python 3.10 or later.

```bash
(
  cd benchmarks/intermittent-edit/repair-cost
  python3 overlap.py
  python3 -m unittest test_overlap
)
```

The worker costs USD 0.0010 in the synthetic export above. One possible allocation gives each of ten equal time slots one tenth of that cost, split equally among distinct active jobs. A runs alone for three slots, A's retry overlaps B for four, B runs alone for two and the worker sits idle for one. Two concurrent attempts on the same job get one share together. Each attempt still has its own direct costs.

```text
A 42 shipping worker=0.0005 total=0.0040
B 42 discount worker=0.0004 total=0.0019
idle=0.0001 other=0.0040 unallocated=0.0005
```

The totals include each job's worker share. The five amounts 0.0040, 0.0019, 0.0001, 0.0040 and 0.0005 sum to the original USD 0.0105. Job intervals come from the controller. Floo reports one worker total. This policy cannot recover each customer's actual CPU on that worker or its share of stored files.

Agent prompt: Show the direct and allocated costs separately. Which amounts stay outside customer totals? Refuse a provisional export or an unresolved outcome.
