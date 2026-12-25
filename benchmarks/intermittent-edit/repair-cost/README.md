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
