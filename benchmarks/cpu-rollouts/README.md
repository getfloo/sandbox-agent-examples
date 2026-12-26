# Resume a batch of CPU rollouts

Grade 1,000 small sorting episodes, interrupt the driver between execution and recording a grade, and finish from the same SQLite checkpoint. A valid zero reward counts as a completed evaluation. A second delivery of a committed result adds no grade.

## Clone and run

Use Git and Python 3.10 or later. From a directory where you want a fresh checkout:

```sh
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
```

Run the following blocks from that checkout in the same shell. Each new temporary directory starts an independent experiment.

```sh
out=$(mktemp -d)
runner=benchmarks/cpu-rollouts/rollout.py
python3 "$runner" run "$out/fresh.db"
python3 "$runner" verify "$out/fresh.db" > "$out/fresh.json"
```

Interrupt a second batch at episode 7. Exit 75 means that the worker returned and the driver stopped before committing its grade. Resume without the interrupt flag.

```sh
exit_code=0
python3 "$runner" run "$out/resumed.db" --interrupt-at 7 || exit_code=$?
test "$exit_code" -eq 75
python3 "$runner" run "$out/resumed.db"
python3 "$runner" verify "$out/resumed.db" > "$out/resumed.json"
```

Compare logical outcomes and attempts:

```sh
python3 - "$out" <<'PY'
import json
from pathlib import Path
import sys

directory = Path(sys.argv[1])
fresh, resumed = [json.loads((directory / name).read_text()) for name in ("fresh.json", "resumed.json")]
assert fresh["attempts"] == 1000 and resumed["attempts"] == 1001
assert {**fresh, "attempts": 1001} == resumed
assert (resumed["valid_grades"], resumed["reward_one"], resumed["reward_zero"]) == (1000, 900, 100)
print("PASS: 1000 grades, 900 ones, 100 zeros; same grades after one retry")
PY
```

[Example resumed summary](sample-resumed.json). Running the completed checkpoint again starts zero additional attempts. For a quicker check, use `--episodes 10` on both `run` and `verify` with a new checkpoint. The full-size assertions above use 1,000.

## What is graded?

Each episode uses its ID and the fixed seed 5293 to shuffle one of two integer lists. The worker returns an ordering. The driver checks the ID, type and multiplicity of the integers, and scores against a fixed ascending answer held outside the worker process. Episode 7 of every ten deliberately sorts backwards and must score zero. Dropping a duplicate, returning the wrong ID, or getting the wrong reward for the fixed policy invalidates the result.

One trusted worker process runs at a time in a fresh temporary directory and leaves a marker with its episode ID. The driver records an attempt before launching it. A unique database key and a transaction commit at most one grade per episode. After a restart it audits the checkpoint, skips committed IDs and retries missing ones. The verifier opens the database read-only, regrades the stored outputs, and fails on an incomplete batch. Directory checks cover this local fixture. A hosted evaluator for untrusted policies needs its own execution boundary.

## Check the failure cases

```sh
python3 -m unittest discover -s benchmarks/cpu-rollouts -v
```

The tests interrupt and resume a batch, replay a completed batch, deliver a duplicate, reject invalid results before commit, reject a corrupted stored reward, and require a clean worker directory.

## Result format for a matched run

Use the same versioned logical fields on every provider. `attempts` counts recorded dispatches, including interrupted attempts. `valid_grades` counts distinct correctly evaluated IDs including expected zeros. `grades_sha256` hashes the ordered IDs, canonical output JSON and rewards; it excludes timings, attempt counts and provider identity.

The local summary sets `provider` to `local`. End-to-end `wall_seconds`, `billed_seconds`, `settled_cost_usd` and `cost_per_valid_grade_usd` are null. Stderr reports elapsed time for each individual invocation. A future hosted driver must measure the complete trial, record lifecycle and resource settings, and obtain settled charges for every attempt before dividing by valid grades. Keep missing measurements null. This example runs no hosted sandbox, training or inference. [AgentEnv quickstart](https://getfloo.com/docs/guides/agentenv)

## Agent prompt

> Run the fresh and interrupted examples locally. Report the valid grade counts, the two attempt counts, and whether the grade digests match. Run the regression tests and identify the check that rejects a missing duplicate integer. Leave provider billing fields null.

The repository’s [MIT license](../../LICENSE) covers this example.

## What if the driver stops after saving a zero?

Run this ten-episode check from the checkout root. Episode 7 is the eighth episode. It earns zero. Exit 75 happens after the transaction commits, before the driver moves on.

```sh
python3 - <<'PY'
import json
from pathlib import Path
from subprocess import run
from sys import executable
from tempfile import TemporaryDirectory

with TemporaryDirectory() as tmp:
    cmd = [executable, 'benchmarks/cpu-rollouts/rollout.py', 'run']
    path = str(Path(tmp) / 'saved.db')
    batch = [path, '--episodes', '10']
    stop = run(cmd + batch + ['--interrupt-after-commit', '7'])
    assert stop.returncode == 75
    result = json.loads(run(cmd + batch, check=True, capture_output=True).stdout)
    assert (result['attempts'], result['valid_grades'], result['reward_zero']) == (10, 10, 1)
    print('PASS: 10 attempts, 10 grades, saved zero counted once')
PY
```

With `--interrupt-at 7` the same ten grades need eleven attempts. With `--interrupt-after-commit 7` the driver skips the saved zero and starts at episode 8. This single-driver replay checks restart accounting. Concurrent coordinators need their own claim and fencing protocol.

## What happens when a worker loses its lease?

Keep the job ID stable. Issue a new attempt number every time the coordinator grants an episode to a worker. A completion must match the current attempt, arrive before its deadline and find the episode still running. The coordinator owns the clock and binds the attempt to the worker.

From the checkout root, run the [lease example](leases.py) and [five tests](test_leases.py).

```sh
python3 benchmarks/cpu-rollouts/leases.py
python3 -m unittest discover -s benchmarks/cpu-rollouts -p test_leases.py -v
```

Expect `PASS: 3 starts, 1 valid zero, 2 cancellations, stale result rejected`.

| Episode | Failure | Outcome |
|---|---|---|
| 7 | A result arrives after another worker takes over | The old attempt loses. The replacement earns zero and that grade counts. |
| 8 | A queued episode is cancelled | No worker starts. |
| 9 | An episode is cancelled after work starts | The coordinator rejects the result. The start still counts. |

The example reopens a local SQLite file and uses a logical clock. A ten-tick lease and a two-start cap are choices for this test. Two coordinators also race to recover one job. A separate race between completion and cancellation permits only one terminal decision. Exhausted jobs stay ungraded.

In a hosted evaluator, keep the job and accepted result outside the test VM. Use a trusted clock at commit time. Check that the previous worker stopped before reclaiming a job. Cancelling a database row does not stop a VM or undo a tool call. Terminate active work separately, check its status and include any billed attempts. No hosted cancellation or external effects are tested here.

> Agent prompt: run both checks locally. Explain why episode 7 gets a zero and the two cancelled episodes get no grade. Show that an exhausted job cannot start a third time.

## Can I pause a batch and reject old work after resuming?

From the repository root with Python 3.12, run the existing sorting actor against a local SQLite coordinator.

```bash
python3 benchmarks/cpu-rollouts/test_pause.py
```

Expect four tests. A pause keeps the zero for episode 7, blocks the late result for 8 and holds 9 in the queue. The controller needs confirmation that the old attempts ended before resuming. One of two concurrent requests advances the batch epoch. A delayed pause, cleanup or queue message from the old epoch has no effect.

The completed path prints `4 starts, 3/3 graded, reward 2/3, zero retained`. A second interruption can exhaust the two-start cap and leave an episode ungraded. Keep the experiment inputs fixed across resumes. This example uses one database per experiment, serializes writes locally and simulates teardown receipts. It never calls a model or a hosted service.


## Can I correct a grader without rerunning the policy?

Use the saved outputs when the task, seed and policy stay fixed and only the rubric changes. The toy worker sorts a list. One rubric checks only whether all the original numbers came back. The corrected rubric also checks their order.

Run this from the checkout root with Python 3.10 or later.

```sh
python3 benchmarks/cpu-rollouts/regrade.py
python3 -m unittest discover -s benchmarks/cpu-rollouts -p test_regrade.py -v
```

Expect six passing tests and the following output.

```text
PASS: 10 saved outputs, only episode 7 changed, 20 grade records
Modeled credits for 1000: regrade 0.029167, rerun 0.466667
```

The [local replay](regrade.py) saves ten outputs once and keeps their digests in a separate database table. The first rubric gives ten points. The corrected one gives nine because episode 7 is reversed. Running the corrected grader again leaves two records per episode, one for each revision. [Tests](test_regrade.py) forbid invoking the actor during regrading. A changed or missing final file rolls back the new grades. A changed seed or inconsistent recorded grade stops the job.

For real work, retain the exact bytes with the input and policy revisions, rubric, seed and image digest. Store the trusted manifest separately. The fixture assumes fixed trusted code and local files. Its worker produces no model output and its directory disappears after the check.

### Cost of a second pass

The second line is a separate model of 1,000 episodes. At [Floo's small VM rates](https://getfloo.com/pricing#pricing-schedule), one active vCPU plus 0.5 GiB uses 0.0525 credits per hour. Regrading takes two assumed full-CPU seconds per episode. Regenerating adds 30. Exclude the shared first pass and assume zero retrieval, startup and warm overhead.

A difference of 0.4375 compute credits leaves that much room for additional costs of preserving and reading the files. With 30 extra full-CPU seconds of retrieval per episode both modeled compute totals match. Add storage, worker charges, any remote inference and the plan floor separately. No provider was timed or billed.

> Agent prompt: rerun both rubrics. Identify the changed episode and explain why a missing file must stop the new scoring pass. Do not call a model.

## How many CPU evaluations should share one start?

Run the same 24 trusted classifiers individually and in groups of four. Each counts the positives it predicts over records 1 through 3,000. Candidate i predicts positive on multiples of i + 2. The parent verifies the result by integer division. A missing, repeated, misplaced or incorrect score fails the check.

From the repository root with Python 3.10 or later, run

```bash
python3 benchmarks/cpu-rollouts/fanout.py
python3 -m unittest discover -s benchmarks/cpu-rollouts -p test_fanout.py -v
```

Expect `PASS 24 scores per layout 0ea2250c54383dffdab7af01f43b74be8eec38f11161647703b442f5c7cac7bb`. The [local driver](fanout.py) bounds concurrency at four subprocesses, each in a new temporary directory. It discards the completed response containing task 7 once in each retry case, then repeats that whole group. No score from the lost response reaches the collector. These local processes provide no isolation for untrusted code.

### Model cost for the same 24 scores

Assume one busy vCPU, 512 MiB of billed memory, one busy second of setup per start and 30 busy seconds per evaluation. Terminate immediately on completion. These durations and resource limits are inputs to the model. The local test neither enforces them nor measures provider speed.

| Scores per start | Responses lost | Starts | Aggregate billed seconds in the model |
|---|---|---|---|
| 1 | 0 | 24 | 744 |
| 4 | 0 | 6 | 726 |
| 1 | 1 | 25 | 775 |
| 4 | 1 | 7 | 847 |

Each provider uses the same seconds. The calculator prints gross compute per batch and per verified score before included usage or subscription fees.

- [Floo](https://getfloo.com/pricing#pricing-schedule) uses (0.045 + 0.5 × 0.015) / 3,600 credits per second.
- [Modal Sandboxes](https://modal.com/pricing) use 0.5 × $0.00003942 + 0.5 × $0.00000667 per second. [One physical core equals two vCPUs](https://modal.com/docs/guide/sandbox-resources). Request 0.5 cores and 512 MiB and assume no burst above either request.
- [E2B](https://e2b.dev/pricing) uses $0.000014 + $0.00000225 per running second. Use an explicit one-vCPU template.

For a hosted comparison fix the image, input, worker count and region. Publish actual allocation, retries, result hashes, wall time, cleanup and settled compute, storage and orchestration charges. Keep request limits and plan floors separate. Divide by accepted scores. A missing score means the batch is incomplete. These inputs differ from the earlier hosted aggregation benchmark.

> Agent prompt: Run both layouts locally, verify the one shared digest and show why losing a single response reverses the cheaper layout. Do not provision a sandbox.

## How often should a CPU worker save its scores?

Start six groups of four. Save after every score, pair or full group. In the failure case the worker finishes task 7 and loses the pending response. A new worker reads its assignment from the collector and computes only the missing IDs.

Use Python 3.10 or later in a fresh checkout. From the repository root run

```bash
python3 benchmarks/cpu-rollouts/checkpoints.py
python3 benchmarks/cpu-rollouts/checkpoints.py --checkpoint-ms 2500
python3 -m unittest discover -s benchmarks/cpu-rollouts -p test_checkpoints.py -v
```

Expect `PASS 24 verified scores in each ledger` and the same digest as [the original fan-out](fanout.py). [The collector](checkpoints.py) verifies each group against integer division, commits to SQLite outside the worker directory and acknowledges before the next score. It reopens the database and verifies saved values before every attempt. [Tests](test_checkpoints.py) reject bad scores, roll back an overlapping insert and detect a damaged ledger.

| Save every | Repeated IDs | Scores computed | Checkpoints attempted | Modeled seconds with one loss |
|---|---|---:|---:|---:|
| 1 | 7 | 25 | 25 | 782 |
| 2 | 6, 7 | 26 | 13 | 800 |
| 4 | 4, 5, 6, 7 | 28 | 7 | 854 |

The model charges one busy second per start, 30 per evaluation and one per attempted checkpoint, including the lost one. The second command sets that last cost to 2.5 seconds. With one loss the first two strategies tie at 819.5 seconds. With no loss and one second per save, saving every four costs 732 seconds versus 750 after each score.

Multiply total busy seconds by 0.0525 [Floo credits per hour](https://getfloo.com/pricing#pricing-schedule), then divide by 3,600 and 24 for modeled test VM credits per accepted score. Assume one full vCPU and 512 MiB, no warm tail and immediate termination. Add actual storage, coordinator, network and other charges separately. The local processes run sequentially with no provider calls. Their timings and memory use do not enter the model.

> Agent prompt: Replay the loss locally. Verify the repeated IDs, explain the acknowledgment boundary and find the checkpoint price where saving pairs ties saving after every score.

## Can cleanup run while two workers regrade a batch?

Run from the repository root with Python 3.10 or later. The [local replay](parallel_regrade.py) uses the standard library and temporary files.

```bash
python3 benchmarks/cpu-rollouts/parallel_regrade.py
python3 -m unittest discover -s benchmarks/cpu-rollouts -p test_parallel_regrade.py -v
```

Expect `PASS 10/10 -> 9/10, two missing scores resumed, archive intact` and eight passing tests.

1. Collect ten synthetic outputs once. The old grader ignores sort order. The corrected grader catches episode 7, which returned all the right numbers in reverse order.
2. Save eight corrected grades. Replay one lost reply. Two threads on separate SQLite connections pick up episodes 8 and 9. While they hold read references, cleanup cannot remove their inputs.
3. The public query joins against one visible grader revision. It returns 10/10 until a transaction checks the ten matching digests and switches the revision. The next query returns 9/10.
4. Delete only the working copies once publication finishes and all readers exit. The fixture rechecks the new grades against the archive. Both grade revisions remain.

The [tests](test_parallel_regrade.py) also pause a duplicate reader until after publication, race admission against retirement and reject a changed seed, altered bytes and conflicting retry. A pending revision protects the cache even between workers. If a process dies before releasing its reference, this example deliberately retains the files. Reconcile dead workers before clearing references in a service.

The coordinator owns all paths and accepts only the two fixed graders for this one batch. SQLite serializes decisions. File removal is separate and retryable. This is application code with no hosted calls.

### When do retained files cost more than regenerating?

For 1,000 final scores, assume 1,010 complete attempts including ten retries before any result commits for those episodes. Each uses a full vCPU and 512 MiB while busy, then stays warm for five seconds. Regrading uses one second to retrieve and two to grade. Regeneration uses 30 or 118 seconds to generate and two to grade.

| Retained per output for a month | Regrade | Regenerate in 32 seconds | Regenerate in 120 seconds |
|---|---:|---:|---:|
| 1 MiB | 0.00011213 | 0.00049764 | 0.00179380 |
| 16 MiB | 0.00060139 | 0.00049764 | 0.00179380 |

Modeled [Floo credits](https://getfloo.com/pricing#pricing-schedule) per final score. Count one incremental archive copy, 1,000 writes and 1,010 reads on the regrade path. Assume regeneration needs no retention. Both omit initial execution, scratch space, extra requests, startup, app, database, transfer, model and plan costs. If you already keep the archive, remove that shared cost. A fresh stochastic sample cannot stand in for the original evidence.

> Agent prompt: Run the replay. Identify the publication transaction, explain why a delayed duplicate still needs a read reference and show which output size changes the cheaper choice.

## What did each customer job cost after a grader crashed?

Run from the repository root with Python 3.10 or later. The [ledger](grader_ledger.py) uses temporary files, SQLite and a local child process. No credentials or provider calls.

```bash
python3 benchmarks/cpu-rollouts/grader_ledger.py
python3 -m unittest discover -s benchmarks/cpu-rollouts -p test_grader_ledger.py -v
```

Expect eight passing tests and these lines.

```text
PASS 4 attempts, 3 jobs, 2 accepted, 1 crashed reader recovered
attributed 0.00527500 + unallocated 0.00104375 = 0.00631875
per accepted job: attributed 0.00263750, org 0.00315938
```

Customer A's grader saves nine scores. A local child registers a read reference and exits with code 23 before grading episode 9. Its parent checks that exact child handle before removing the matching reference. A live child keeps its pin. The pending revision still blocks cleanup. The retry grades episode 9 and publishes one complete scorecard. A scorecard with a valid zero counts as a completed job. Customer B's two outcomes are synthetic inputs.

A lost network connection cannot prove a remote worker exited. This local check assumes a surviving parent and no delegated work. Leave uncertain readers in place until the coordinator can confirm termination.

### Reconcile once per window

The synthetic input mirrors selected [Floo CLI billing fields](https://getfloo.com/docs/cli/billing#sandboxes), with decimal strings for reproducibility. Every amount below is modeled. No measured process duration feeds the ledger.

| Customer and job | Outcomes | Test VM credits | Allocated Lite credits |
|---|---|---:|---:|
| A / suite | Crash, then pass | 0.00181250 | 0.00082500 |
| B / suite | Pass | 0.00090625 | 0.00041250 |
| B / lint | Failed | 0.00090625 | 0.00041250 |

The app assigns one sandbox ID per attempt. Its trusted coordinator does equal work for each attempt, so each takes one quarter of the shared worker total. This allocation is an app policy. The 32 MiB-month of shared workspace files stays unallocated. The org figure includes this storage and the terminal failure, divided by two completed jobs. Keep the subscription separate.

For your own data, adapt the window, ID map, coordinator ID and allocation rule in a private copy. Use an unfiltered org export, parse money with decimal precision and investigate any unmatched amount before assigning it. Recompute the window if a later export changes. Never add two snapshots of the same window. Keep real reports out of this repository.

### Compare the same four test attempts

Assume 60 busy seconds at one vCPU and 512 MiB plus six attached idle seconds each. All four attempts consume the full interval. This fixes time and memory across providers and assumes equal throughput. No startup, bursts, storage, plan allowances, coordinator, transfer or inference are in the VM comparison.

| Test VMs only | Pricing calculation | Gross usage |
|---|---|---:|
| [Floo](https://getfloo.com/pricing#pricing-schedule) | (240 × 0.0525 + 24 × 0.01875) / 3600 | 0.003625 credits |
| [E2B](https://e2b.dev/pricing) | 264 × (0.000014 + 0.00000225) | $0.004290 |
| [Modal](https://modal.com/pricing) | 264 × (0.5 × 0.00003942 + 0.5 × 0.00000667) | $0.00608388 |

Request one vCPU on E2B. On [Modal](https://modal.com/docs/guide/sandbox-resources) request 0.5 physical cores and 512 MiB. The higher of usage or request applies per resource. Floo's small VM can use one vCPU and holds 0.25 while idle. This is a rate comparison, not a speed test or invoice.

The extended Floo scenario assumes a trusted 512 MiB Lite coordinator uses one full vCPU for 24 seconds and spends 624 seconds on RAM standby, including 264 seconds of serial test attempts and 360 seconds of waits. Its cost is (24 × 0.0525 + 624 × 0.0075) / 3600. Assume the test VMs stay detached for those waits. Keeping one small test VM attached at the CPU floor for 360 more seconds would add 0.001875 credits with the same coordinator. File reads that require disk or a running background process can change this calculation.

> Agent prompt: Trace the crashed attempt through recovery. Reconcile the ledger, explain why the file cost stays separate and recompute the provider comparison using the same VM shape.

## Can two overlapping shards finish one run?

From the repository root with Python 3.10+ and SQLite, use a new output directory.

```bash
python3 benchmarks/cpu-rollouts/overlap.py --save shard-evidence
python3 -m unittest discover -s benchmarks/cpu-rollouts -p test_overlap.py -v
```

```text
14 executions, 12 grades, reward 11, 1 completion, replay added 0
modeled credits per grade 14 starts=0.000716744 12 starts=0.000639487
```

The first shard covers episodes 0 through 7. A retry covers 6 through 11. Both return the same outputs for 6 and 7, including the zero reward for 7. The controller checks the exact run, policy, seed, grader and ordered IDs. It accepts four new grades from the retry. Changing the output for 7 while retaining a zero reward rejects the whole conflicting shard. The tests compare both paths with a retry of only the missing IDs.

Inspect `first.json`, `retry.json` and `run.db` in the output directory. The last grades and the single completion row commit together. A replay of an accepted shard cannot add another completion. The fixture uses one trusted SQLite database per run and authorized fixed shard assignments. It exercises duplicate result handling, not lease ownership, external delivery, hosted isolation or concurrent VM capacity.

The separate [Floo pricing](https://getfloo.com/pricing#pricing-schedule) model charges each small VM start for 30 seconds at one vCPU and 5 seconds at the 0.25 vCPU floor with 512 MiB throughout. Both cases add one 512 MiB worker for 10 seconds at one vCPU and 140 seconds on memory standby, plus 12 accepted 4 MiB outputs retained one month, each with one write and one read. CPU, memory and Storage use the same rates for both. The test uses short local processes. No hosted runtime or price was measured. Budget startup, transfer, extra files, database, model calls and subscription separately.

Agent prompt: Inspect the ledger, verify the valid zero and compare the completion digest with the missing-only control. Show which duplicate submissions incurred extra modeled compute and which were only a replay of saved bytes.

## What if the policy changes before the grader commits?

Use Python 3.10+ with SQLite from the repository root. Use a new output directory.

```bash
python3 benchmarks/cpu-rollouts/policy_switch.py --save policy-evidence
python3 benchmarks/cpu-rollouts/preflight_cost.py
python3 -m unittest discover -s benchmarks/cpu-rollouts -p test_policy_switch.py -v
```

```text
episode 7, generation 1 stale, generation 2 accepted once, reward 1
100 grades, reward 90, repeat starts 100, check starts 90
warm=0s repeat=0.001458333 check=0.001525133 first saving=15 hits
warm=5s repeat=0.004062500 check=0.003868883 first saving=6 hits
```

The first replay holds a grade after the old actor returns. The controller switches the policy from descending to ascending and then releases the old grader. It verifies the generation, policy, grader, episode and seed inside the write transaction. A second switch back to the same policy still creates a new generation. Inspect the active and accepted tables in `policy-evidence/policy.db`. The fixture uses one trusted database per experiment and one episode per generation. The app must issue and protect the assignment.

### What does checking first cost?

The second replay precomputes ten outputs once. It compares redoing all 100 pure sorting episodes against verifying the ten saved results, including a valid zero, and running the other 90. Both paths produce identical per-episode outputs. Each local actor uses a separate temporary directory.

The separate model uses [published rates](https://getfloo.com/pricing#pricing-schedule). Assume one small VM per new attempt at one vCPU and 512 MiB for one second plus the stated warm interval at the 0.25 vCPU floor. Checking adds 100 Storage reads of preexisting status records and 100 milliseconds of full CPU per record on a 512 MiB worker. Both paths must enforce uniqueness and validate outputs. Count only incremental compute and reads here. Exclude shared setup, retained data, transfers, baseline coordination, startup, other services and subscription fees.

Use the smaller modeled amount only for safe, repeatable work. Never replay a mutation just because its receipt is missing. Local seconds, VM performance and concurrency were not measured.

Agent prompt: Compare the number of unique outcomes with the number of executions. Test one fewer hit than the first saving for both warm intervals. Explain why a zero remains a completed episode.

## Can two partial policies complete one batch?

From the repository root, use Python 3.10+ with SQLite and a new output directory.

```bash
python3 benchmarks/cpu-rollouts/batch_generation.py --save batch-evidence
python3 -m unittest discover -s benchmarks/cpu-rollouts -p test_batch_generation.py -v
```

```text
4 distinct IDs across policies, 2/4 current, missing 6 and 7, no completion
generation 2 complete once, 4/4 current, reward 4
warm=0s hits=11 repeat=0.001458333 100 reads=0.001510550 1 read=0.001444418
warm=5s hits=4 repeat=0.004062500 100 reads=0.004112633 1 read=0.004046501
```

Inspect the policy, grade and completion tables in `batch-evidence/batch.db`. The local controller retains two old zero scores. Its fixed episode list, seed and grader apply to every generation. A new policy needs its own four grades. Every submission rechecks its assignment inside the transaction that can complete the batch. Tests race two final submissions and abort a completion insert to check rollback. This assumes trusted local actors and one SQLite database per run.

The last two lines model a separate 100-episode workload in credits at [Floo rates](https://getfloo.com/pricing#pricing-schedule). Each row compares repeating all episodes, checking 100 separate objects and checking one prebuilt status manifest. Each check strategy uses ten full CPU seconds total on a 512 MiB worker. Each attempted episode uses one second at one vCPU and the stated warm time at 0.25 vCPU with 512 MiB throughout. Count only these resources and Storage reads. Exclude manifest creation, retention, transfers, startup, coordination, other services and plan fees. Use a trusted manifest for one specific policy generation and validate again at commit. The replay makes no hosted calls and measures no provider timings.

Agent prompt: Show why four distinct IDs across both policies give the wrong completion. Find the first hit count at which one manifest beats repeating, then change the warm interval.

## What if a status lookup returns only some grades?

Use Python 3.10+ from the repository root.

```bash
python3 benchmarks/cpu-rollouts/status_reads.py
python3 -m unittest discover -s benchmarks/cpu-rollouts -p test_status_reads.py -v
```

The local fake reader returns grades 9 and 6 out of order. Only 7 and 8 need a second read. Episode 6 has a valid zero. The retry finds 7, leaving 8 as the only candidate to claim. A key still unprocessed at the retry limit stays unresolved. A generation change invalidates the plan.

This models a reader that identifies unprocessed keys and provides one trusted generation. [BatchGetItem](https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_BatchGetItem.html) illustrates partial, unordered replies. The application supplies the generation check. No service is called.

The separate [Floo Storage calculation](https://getfloo.com/pricing#pricing-schedule) replaces 100 reads with one existing manifest. The difference is 0.000066132 credits before writes. Seven additional writes leave 0.000007682 credits saved. Eight cost 0.000000668 credits more than separate reads. Count only extra writes per check. Include preparation, storage, transfer and any extra compute in your own estimate.

Agent prompt: Exhaust the read retry budget and show which IDs must wait. Recalculate the write threshold when several checks share the same manifest.

## What if the acknowledgement disappears after a retry commits?

With Python 3.10 or later from the repository root:

```bash
python3 benchmarks/cpu-rollouts/settle.py
```

One temporary SQLite database identifies the batch. Episode 7 loses its lease. The original actor exits before the replacement is admitted. A delayed result from attempt 1 cannot overwrite attempt 2. The driver commits a valid zero and exits without sending a response. Its successor reads the committed row, rejects a duplicate delivery and finishes the other episodes in fresh local processes.

Expect 1,001 starts, 1,000 grades, 100 zeros and a reward sum of 900. The local replay uses a logical clock and does not exercise a hosted service. The [Floo rate model](https://getfloo.com/docs/guides/sandbox-sizes#pricing) assumes two seconds at one full vCPU and five seconds at the idle floor on 512 MiB per start, including the superseded one. Modeled VM credits per recorded grade are 0.000055263542. Add worker, storage, transfer, plan and any inference costs separately.

## Does the simulator need a CUDA device?

If the rollout itself requires CUDA, check hardware support before dispatching any episodes. From the repository root with uv, run

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/cpu-rollouts/check_gpu.py
```

Setup may download Python and the SDK. The test supplies no credentials and refuses network connections. Expect A100 and H100 to be rejected before transport by the pinned Floo Python client. A GPU request is never sent.

For a provider that offers GPUs, record queue time, first valid output, device model and software versions per attempt. Compare total measured charges across all attempts divided by unique accepted rollouts. A retry can add cost without adding a result. If none pass, report the failures without a unit price. This check measures no GPU or provider performance.

Agent prompt: Distinguish a CPU rollout calling a remote model from a simulator that requires a local CUDA device.

## How many mixed evaluations can I run together?

With Python 3.12, from the repository root:

```bash
python3 benchmarks/cpu-rollouts/test_mixed.py
```

Three checks use the existing scorer. One fixed group has four 1-vCPU, 512 MiB tasks and one 4-vCPU, 8 GiB task. Each group stays with one dispatcher. With 64 available vCPUs the app can admit eight groups. One small Lite worker fits three groups under its child limit. Keep two children open without attached VMs and it fits two. Three small Lite workers with no other children fit seven groups in total.

The SQLite test generates outputs in one process. Reopen the batch with 999 accepted grades. After simulated confirmation that the missing attempt ended, replace only episode 4. Reject a delayed result, a wrong episode and duplicate delivery. Expect 1,000 grades and 900 points.

The [compute model](https://getfloo.com/docs/guides/sandbox-sizes#pricing) assumes 800 small and 201 large attempts including the retry. Each uses 30 seconds at 1 or 2 actual vCPUs respectively, then five seconds at its 0.25 or 1 vCPU floor. Memory stays attached for all 35 seconds. At 0.045 credits per vCPU-hour and 0.015 per GiB-hour, expect 0.76864583 test VM credits, or 0.000768646 per grade. Excludes startup, app or worker usage, storage, model calls, transfer and plan fees. No throughput, host capacity or cost is measured.
