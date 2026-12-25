# Can an agent restart a long job without redoing every file?

A trusted local worker summarizes two binary exports. The second command finishes the computation but exits after writing only a partial response. The collector keeps the first result and tells a fresh worker which input to repeat.

If the computation must stay in memory for two hours, [test the original process after a reader disconnects](continuity/). The restart example below uses saved intermediate results.

## Run locally

Use Git, Python 3.10 or later and uv. From a fresh directory run

```bash
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
python3 benchmarks/long-job/recover.py
python3 -m unittest discover -s benchmarks/long-job -v
uv run --no-project --python 3.12 --with floo-sandbox==0.5.5 python benchmarks/long-job/sdk_paths.py
```

Expect `PASS attempted=[0, 1] resumed=[1] repeated=[] accepted=2`, three passing tests and `PASS one path and three client errors`. The last command can download Python and the published SDK. It never creates a client connection to a provider.

## What the checks prove

- [Recovery](recover.py) uses files of 8,388,608 and 8,388,609 bytes. Both are local files. Each receipt contains a part number, byte count and SHA-256. The parent compares each receipt with its trusted input before renaming it. The collector directory survives worker exit. A second replay has nothing left to compute. A receipt from the wrong part fails.
- [Client errors](sdk_paths.py) uses the real Python SDK filesystem wrapper with an in-memory session. It round-trips text, rejects a relative write path and translates simulated missing-file and directory errors. This tests client behavior only. For hosted file routing see [which calls need a machine](https://getfloo.com/docs/guides/sandbox-files#which-calls-need-a-machine).
- The parent waits for process exit before reassigning work. This single-coordinator test does not simulate a network partition, concurrent ownership, durable cloud storage or a security boundary. On a real service, wait for confirmed ownership, validate the input version and keep receipts outside disposable workers.

## Model the wait

Use 100 successful jobs with two 60-second steps apiece and ten extra full second-step attempts after interruption. Charge one full vCPU and 512 MiB during execution. Add five warm seconds at the CPU floor after each attempt. Leave 30 minutes between the end of the first command and the second. Both cases retain one aggregate GiB-month of files.

At [Floo rates](https://getfloo.com/pricing#pricing-schedule), 210 attempts use 0.183750 compute credits while busy and 0.00546875 while warm. File storage adds 0.0334 credits. Detaching gives 0.22261875 credits. Holding the VM for the rest of the waits adds 100 × 1,795 seconds at 0.01875 credits per hour. Total usage becomes 1.157514583 credits. Divide by 100 completed jobs. The warm time already includes the first five seconds of each gap.

These nominal durations are independent of the local test. Assume an external coordinator and no model calls. Include plan minimums, app or worker usage, startup, transfers and storage operations separately. The script neither sleeps for 30 minutes nor measures hosted charges.

> Agent prompt: Run the checks locally. Explain why task 1 alone reruns, how a directory read differs from a missing file and where the 1,795 seconds come from. Do not provision a sandbox.

## What if the original worker is still alive?

The [ownership replay](ownership.py) gives two real Python subprocesses separate temporary directories. They compute a synthetic report with no external effects. Only the parent can publish results through the coordinator. A logical clock simulates missed heartbeats. No real network outage is induced.

From the repository root with Python 3.10 or later and SQLite 3.35 or later run

```bash
python3 benchmarks/long-job/ownership.py
python3 -m unittest discover -s benchmarks/long-job -p test_ownership.py -v
uv run --no-project --python 3.12 --with floo-sandbox==0.5.5 python benchmarks/long-job/sdk_status.py
```

The last command uses uv and can download Python and the SDK. Expect five passing tests and `PASS two live workers, one takeover, one accepted total of 1100 cents`. The [SDK check](sdk_status.py) replaces client selection with a mock and calls the actual Python wrapper. Its three observations are `unknown`, `unfinished` and `exited 0`. None accepts a report.

1. Attempt 1 commits 1,200 cents of verified input progress. It stops renewing but stays alive. A claim at tick 9 fails.
2. At tick 10 two connections compete for the expired generation. One changes it to 2 and reads the checkpoint. Its worker skips the completed step.
3. Attempt 1 finishes first. Its renewal, checkpoint and result are refused. Attempt 2 subtracts 100 cents and commits 1,100. Replaying that completion after the acknowledgment is lost returns the receipt. A different amount conflicts.

The [tests](test_ownership.py) also exercise renewal before expiry, the two-attempt limit and rollback on corrupted progress. The ledger holds one fixed job and revision. For an app, key by authenticated owner, job and immutable input version. Use database time, a trusted dispatcher and a conditional transaction at every write. A generation number is not an authentication credential. Separate workers need separate output paths. Only publish a pointer after verifying the winning bytes.

An expired lease cannot stop a process. Overlap is appropriate here because both computations are safe to repeat and cannot publish directly. For a charge or notification, reconcile with the destination before replay. A database check after an external side effect cannot undo it.

### Price work that did not win

Assume 100 accepted jobs. Every original job uses 40 busy seconds preparing input and 20 finishing. Ten replacements each use another 20 seconds from a checkpoint or 60 from scratch. Include five warm seconds per attempt. At [Floo's rates](https://getfloo.com/pricing#pricing-schedule), one full vCPU and 512 MiB use 0.0525 credits per hour. The attached idle rate is 0.01875. The three modeled costs per accepted job are about 0.00090104 credits without retries, 0.00093281 with resume and 0.00099115 with full restarts. Add actual checkpoint, coordinator, transfer, boot, storage and plan costs. No local timing is used as provider usage.

> Agent prompt: Run the offline replay. Identify the exact transaction that transfers authority, show why the first result is stale and explain when the coordinator must stop instead of launching another worker.

## Can a late upload replace an accepted report?

Run from the repository root with Git and Python 3.10 or later. The [replay](artifact.py) uses synthetic CSVs, temporary local files, two threads and SQLite. No credentials or network calls.

```bash
python3 benchmarks/long-job/artifact.py
python3 -m unittest discover -s benchmarks/long-job -p test_artifact.py -v
```

Expect `PASS 2 races, replacement CSV intact`, the same SHA-256 starting with `033706f8` twice and eight passing tests. Both CSVs have the same length. The customer must see 11, even when the worker reporting 99 finishes last.

* The first worker stalls before uploading or after the app writes a private copy. At tick 10 its lease expires. The replacement wins and the first worker continues.
* The app allocates each staging path, checks bytes against a trusted decision, and writes the verified buffer to a fresh private key. Only the current lease can record that key. Download looks up the customer, job and input revision and checks the size and digest again.
* The [tests](test_artifact.py) also change staging after acceptance, corrupt the private copy, replay a lost reply and stop between the file and database writes. An unreferenced copy occupies space but no customer can select it via the lookup.

This models application logic. In a service, authenticate the reader and worker separately, resolve their scope server-side and keep storage credentials out of worker code. The two directories here simulate that separation without enforcing permissions. Use database time for the lease. The expected digest binds bytes to an earlier review. It cannot tell you whether the analysis was correct.

### Include unpublished bytes

The offline calculator uses [Floo's published rates](https://getfloo.com/pricing#pricing-schedule) for 110 attempts yielding 100 accepted reports. Each attempt uses one busy vCPU and 512 MiB for 60 seconds, then five seconds at the warm CPU floor. Assume 10 MiB per object for one month and one write and one read per object, including audit reads of unused copies.

Retaining 110 uploads and 100 private copies costs 0.00169504 modeled credits per accepted report including VM time. Copying all ten losers too brings it to 0.00172856. The amounts exclude the app, database, model calls, workspace, network, additional requests and plan commitment. The replay uses tiny files and measures no provider charges.

> Agent prompt: Run both races and the tests. Show which CSV a customer can retrieve after the late upload, identify the write that selects it and explain how to find a copy left by a crash without serving it.

## Can cleanup race an interrupted upload?

Run from the repository root with Python 3.10 or later. These commands use only temporary files and SQLite.

```bash
python3 benchmarks/long-job/transfer.py
python3 -m unittest discover -s benchmarks/long-job -p test_transfer.py -v
```

Expect `PASS 1 partial removed, 1 accepted report`, a digest beginning `7557ec9f` and ten passing tests.

The [fixture](transfer.py) has one CI job, a known two-part CSV and one replacement budget. The first upload stops after the header. At tick 10 the app retires that slot and starts a replacement under a new key. A cleanup plan taken halfway through the replacement cannot remove the completed file.

* Resume by sending the next verified part. An identical repeated part returns the current offset in parts. Wrong bytes or a different commit and suite revision fail.
* Insert the receipt and set the slot to accepted in one transaction. Readers use only that receipt. They check the file again before returning bytes.
* Cleanup first compares the slot, part count and digest with its plan. It can retire only an expired open upload without a receipt. Retired keys cannot be reused. A second step verifies the bytes before removal. A mismatch stops cleanup for review.

The [tests](test_transfer.py) race two SQLite connections and force both orderings separately. They use synthetic ticks around the deadline. Use database time in a service. A crash between a file append and the database write can leave unexpected bytes. Keep those for review. A crash after unlinking lets the next pass finish retirement.

This is a single trusted writer design. The local lock covers all file changes. On remote storage, fence the slot in the app, drain any outstanding writes and use private, never-reused keys. If another writer can replace a key, require an atomic version precondition from the storage backend or leave it alone. The part count is an app version, not a storage generation.

### Retry the transfer or rerun the test?

The separate [Floo rate model](https://getfloo.com/pricing#pricing-schedule) assumes 1,000 accepted results. Each attempt uses one full vCPU and 512 MiB for 120 seconds plus five warm seconds. Each output consists of two 4 MiB objects. Count one write and read per object, including verification of abandoned parts. Retain each for one billing month.

| Recovery after 20 interruptions following the first part | VM starts | Objects | Credits per accepted result |
|---|---:|---:|---:|
| Resume from a verified source outside the VM | 1,000 | 2,000 | 0.00205502 |
| Run the test again and upload both parts | 1,020 | 2,020 | 0.00209333 |

The first row assumes that source already exists. Include the cost of keeping it, the app, database, extra requests, transfer, startup, workspace and plan before choosing a strategy. The fixture uses tiny CSVs and does not measure provider usage.

> Agent prompt: Run the tests. Identify the two competing database decisions, then show why a stale cleanup plan and a changed file each prevent removal.

## What does one five-minute job each night cost?

Use Python 3.10+ from the repository root. The calculator runs offline.

```bash
python3 benchmarks/long-job/nightly.py
python3 benchmarks/long-job/nightly.py --failed-seconds 300 --warm-seconds 155
python3 -m unittest discover -s benchmarks/long-job -p test_nightly.py -v
```

Thirty 300-second runs at one full vCPU and 512 MiB use 0.131250000 credits. The second command adds one failed attempt and five warm seconds after each of 31 attempts. Expect 0.136432292 credits total and 0.004547743 per completed job. Use billed durations, including setup. The example assumes no other billable intervals.

Set `--nights` to the number of successes and `--seconds` to the billed duration per success. All other flags take totals for the period. Use `--standby-seconds` for 512 MiB in RAM, `--paused-seconds` for 512 MiB on disk and `--workspace-mib-hours` for retained files. Enter a given machine second once. A detached regular VM adds no compute. At [Floo rates](https://getfloo.com/pricing#pricing-schedule), a GiB-month uses 730 hours. Budget plan fees, scheduling, other worker time, transfers, requests and model calls separately.

The independent hour compares two full vCPUs throughout (120 vCPU-minutes), two for ten minutes and 0.5 for fifty (45), and a 0.25 vCPU Lite worker for an hour plus two vCPUs for ten minutes (35). The VM has 2 GiB and Lite has 512 MiB. The split requires both slots. These are resource assumptions, with no extra warm time. No benchmark established equivalent output or speed.

Agent prompt: Reconcile the per-success total. Compare the split with the idle floor and explain why a CPU ratio cannot predict an invoice.
