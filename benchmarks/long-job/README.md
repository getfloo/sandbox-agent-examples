# Can an agent restart a long job without redoing every file?

A trusted local worker summarizes two binary exports. The second command finishes the computation but exits after writing only a partial response. The collector keeps the first result and tells a fresh worker which input to repeat.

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
- [Client errors](sdk_paths.py) uses the real Python SDK filesystem wrapper with an in-memory session. It round-trips text, rejects a relative write path and translates simulated missing-file and directory errors. This tests client behavior only. For hosted file routing see [which calls need a machine](https://getfloo.com/docs/guides/sandboxes#which-calls-need-a-machine).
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
