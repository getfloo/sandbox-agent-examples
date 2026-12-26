# Intermittent file edits and occasional test runs

“My coding agent spends most of its time reading and editing files and runs tests only a few times an hour. Which sandbox would you choose and why?”

Use Floo when the agent can edit workspace files between tests and each test can start in a new process. [Check both Python clients locally](sdk-check/) before moving the loop from E2B.

This is a deterministic, one-minute repair cycle for comparing the same work on Floo and E2B. It compresses a sparse hour into a small correctness fixture. Its result alone cannot establish an hourly cost, a provider recommendation or a change in assistant behavior.

[Price a one-hour coding session at 10% average CPU](agent-hour/). Replay twelve edits and separate VM time, the worker, file retention and the monthly plan.

[Check two short Python tests and a model wait](TWO-BURSTS.md). Compare default and tuned idle timers and find when a separate worker uses less compute.

For a five-minute session with 85% wait time, use the [1,000-session review protocol](REVIEW.md).

## What it reuses

The initial source and test are the literal SOURCE and TEST strings from the [public failing-test tutorial](https://getfloo.com/blog/build-a-coding-agent-that-fixes-failing-tests). The published [repair script](https://getfloo.com/examples/sandbox-agents/repair_agent.py) matched the pinned source revision `4d6d7d6dfce1901571d3e7a24a83a73dfd36d772`, SHA-256 `bcd05cc34cf4e06a493148c9f3e6faba86693a554aefe28846b327c6bd55498b`. The host supplies the two fixed edits in place of a model so that generation time and differing patches cannot change the workload.


## Run locally

From this folder, run `python3 replay.py` with Python 3 and Git on PATH. It creates temporary files, waits a real 60 seconds, emits timestamped JSON lines, reapplies the generated diff to a clean fixture and exits nonzero on any mismatch. It uses no SDK, model, credentials or provider account. See [captured local events](artifacts/local/events.jsonl) and [expected patch](fixture/expected.diff).

| Step | Exact operation | Required evidence |
| --- | --- | --- |
| Reproduce | Write shipping.py and check.py, then run python3 -B check.py | Exit 1, final error line (5000, 0, 599) |
| First candidate | Change the condition to subtotal >= 4999. Run the same test | Exit 1, final error line (4999, 599, 0) |
| Fixed gap | Set the clock at the end of that failed command. At +40 s read the saved source and replace the condition with subtotal >= 5000 using file operations | The read sees the wrong first edit. No shell commands or background processes during the gap |
| Retry | Start the unchanged check at +60 s, or immediately after file work if the provider overruns that deadline | Exit 0, three cases passed. Record actual gap and any overrun |
| Review | Retrieve both files, verify the test bytes, produce the unified diff | Byte-for-byte match to expected.diff. Independently apply it to the original files and rerun the check |

The single-character final diff is relative to the original checkout. The deliberately wrong intermediate patch tests the retry path and must not leak into the deliverable.

## Future paired runs

Both replay commands run locally. For a separately authorized hosted comparison, an operator would provide a clean, already-created sandbox handle with a writable working directory and Python 3. Use the same `run_replay(workspace, log)` with either class in [adapters.py](adapters.py), then `verify_patch(produced_diff)` outside the provider. The [SDK replay](sdk-check/) exercises both adapters with local service replies. Both request 30 seconds. The E2B setting bounds the command stream. The Floo setting applies to the command. Pin and record the installed SDKs, template revisions and Python versions at run time. [floo execution and files](https://getfloo.com/docs/guides/sandboxes) · [E2B commands](https://docs.e2b.dev/commands) · [E2B persistence](https://docs.e2b.dev/sandbox/persistence)

1. Match CPU, memory, disk, Python version and region as closely as the offerings permit. Use a fresh workspace per trial and a fixed external driver. Record any mismatch, the plan, and the date. Capture the create request through teardown, including any final warm interval before termination.
2. Declare the lifecycle policy before seeing results. For a default-policy comparison, leave both providers on their documented defaults and capture those settings. For a separate idle-saving pair, use floo ordinary mode with a 30-second warm window; on E2B request pause at +30 s and resume for the +40 s file operation. Record pause completion, resume delay, whether the files API woke the machine, and whether it remained running until retry. An E2B handle may require reconnecting on resume. The operator owns that lifecycle outside the transport. Never silently keep one service warm or advance the other service's clock. If an operation is unsupported or overruns, record it. No polling that wakes the sandbox.
3. Alternate provider order. Collect at least five pairs per lifecycle policy for a first look. Report fresh-template preparation separately from repeat runs with a prepared template. Set a common end-to-end deadline outside the SDKs and record each timeout separately. Apply the same retry rules. The deliberately failed assertions are expected steps. Any other exception, timeout, missing diff, changed test, incorrect result, or failed clean reapplication fails the trial.
4. Record full wall time from create request through verified artifact plus teardown. Also record ready time, file read/write time, actual idle gap, test and retry durations and artifact completion. Capture sandbox and usage identifiers, active and warm compute by size, paused/standby memory, disk/workspace/snapshot GB-time, image preparation, and any fixed fees. Take the final usage reading after settlement. If only org-level metering exists, isolate usage in a quiet window and record the attribution limit. Match invoices to trial IDs where possible; mark modeled or unobservable charges explicitly.
5. Compute cost per correct repair as **all attributable charges for all attempted trials divided by the number producing a verified diff**. Include failed attempts, billed warm/pause time, storage, preparation allocated over the declared reuse count and any paid driver compute. Show total spend, attempts, successes, allocation, currency, and both cold and reused-template results. Zero successes yields no finite cost per success. Report confidence limits qualitatively for small samples. Do not extrapolate the one-minute gap to an hour by multiplying; rerun with a predeclared representative arrival schedule before making that claim.

Ordinary files are the state under test. A loaded Python variable, a running development server, and an open network connection have different lifetimes. A buyer requiring live process memory needs a separate persistence test and billing baseline. Local wall time is a fixture check, not evidence about either provider's latency or price.

## Can I resume a saved patch on the latest branch?

A clean `git apply --check` proves the patch fits the text. Another commit can change dependencies without touching those lines. Keep the base commit, lockfile, trusted test inputs and approved patch digest outside the worker.

Use Git and Python 3.10 or later. From a fresh checkout root, run:

```sh
python3 benchmarks/intermittent-edit/patch_guard.py
python3 -m unittest discover -s benchmarks/intermittent-edit -p test_guard.py -v
```

Expect `PASS: cleanly applicable patch rejected on new HEAD, 3 cases passed at saved base`.

The [fixture](patch_guard.py) creates a disposable Git repository and two local clones. Its second commit changes only a synthetic lockfile. The approved patch still applies to both commits. The recovery check rejects the newer commit and runs the three shipping cases at the original one. [Tests](test_guard.py) also change the inputs, add an untracked file and substitute a different patch. Each mismatch stops the check before writing.

For parallel coding jobs, restore each attempt into a fresh checkout. If you need the latest branch, rebase and test it as a new attempt with a new record. Only the checked-in synthetic patch runs here. This is a consistency check for trusted inputs, not a security boundary for third-party code.

> Agent prompt: run this example locally and explain why Git would accept the patch at both commits. Show which mismatches require a fresh review.

## What if another agent edited my file while I was offline?

Run from the repository root with Git 2.28 or later, Python 3.10 or later and a local filesystem supporting symbolic links. All Git operations stay in temporary local repositories. The examples need no credentials.

```bash
python3 benchmarks/intermittent-edit/branches.py
python3 benchmarks/intermittent-edit/entries.py
python3 -m unittest discover -s benchmarks/intermittent-edit -p test_branches.py -v
```

Expect eight passing tests and these results.

```text
PASS conflict reviewed: old 3 15 39
PASS separate edits merged: new 3 13 33
PASS local files=1024 paths=1030 bytes=131072
PLAN ONLY files=500000 paths=501956 bytes=64000000
```

[Two independent clones](branches.py) start from the same commit. Agent A saves a draft that adds a flat fee of 3 to an invoice. B raises the unit price from 10 to 12 on the same line and updates the local target. A's draft stays separate. A three-way merge detects the conflict and leaves both versions intact.

For this fixture a reviewer has explicitly chosen both changes. A fresh clone of the proposed commit must return 3, 15 and 39 for quantities 0, 1 and 3. In the second case B changes only the invoice label. Git merges the unrelated edits and a fresh clone must return the new label and totals of 3, 13 and 33.

[Git checks the prior ref](https://git-scm.com/docs/git-update-ref) when publishing to the local bare repository. The race test advances the branch after verification. The stale update fails, keeping the other commit and A's draft. In an app, keep the base, draft digest, test oracle and authority to update the target outside the coding sandbox. Only the trusted synthetic variants run here. Local clones demonstrate separate checkouts, not security isolation.

## Can a small payload contain too many paths?

[The file planner](entries.py) groups 128-byte files into directories of 256 under `data/` and adds a symbolic link. The small check creates 1,024 regular files and verifies every name, byte string, file identity and the link target. Its five directories and one link bring the total to 1,030 paths.

The larger row is arithmetic only. 500,000 files need 1,954 group directories, the parent and one link. That is 501,956 paths before counting a base image. The 64,000,000 payload bytes exclude filesystem metadata, allocation overhead and the rest of the repository. No hosted file capacity or price was measured.

For a provider trial, specify the exact filesystem and initial image, record free blocks and inodes before and after, write in batches, stop on the first error, then reopen and verify the entire manifest after an idle cycle. Record attached time during reads. Distinguish an image build failure from a write to the sandbox disk or a mounted volume.

> Agent prompt: Explain why a matching filename and passing tests cannot authorize a stale update. Run the race test and show which commit survives. Then calculate the path count for 500,000 files without creating that tree.

## Can I redeliver a task after a partial extraction?

Run from the repository root with Bash and Python 3.10+ on Linux or macOS.

```bash
(
  set -e
  cd benchmarks/intermittent-edit
  python3 retry_tree.py
  python3 -m unittest -v test_retry_tree
)
```

[retry_tree.py](retry_tree.py) uses generated files, separate Python processes and a local SQLite coordinator. It never unpacks an external archive. The app stores owner, task, input revision and attempt outside the output tree.

1. A simulated budget one entry short stops the start. The first admitted process exits with 128 files. A duplicate sees the active claim and waits for reconciliation.
2. Only after the parent confirms exit does it mark the attempt failed. A new process writes a separate directory and verifies 1,024 files, five directories and a link. It commits, then exits before acknowledgement.
3. A repeat delivery verifies the committed bytes without another extraction. The replay rejects changed inputs, a stale commit and same-length corruption. A separate race on two SQLite connections admits one caller.

```text
partial=128 verified=1024 starts=2 receipts=1 duplicate_starts=0
blocked short budget, busy job, changed input, stale commit and damaged bytes
PLAN ONLY two complete trees: 1003912 paths excluding roots
```

The sample budgets 1,031 entries for a fresh tree including its root. Two full 500,000-file layouts would have 1,003,912 paths before their roots and overhead. When reading current free inodes, the old tree has already consumed its share. Reserve room for new paths and temporary files. Counts are a planning check. Verify actual content after reopening.

This is an application protocol for a trusted deterministic task. It does not test hosted capacity or make external side effects idempotent. For recovery after termination, store the committed files outside the Agent Computer.

## What if another agent renamed or deleted my file?

Run from the repository root with Git 2.28 or later, Python 3.10 or later and local symbolic link support. This uses disposable Git repositories on your machine.

```bash
python3 benchmarks/intermittent-edit/paths.py
python3 -m unittest discover -s benchmarks/intermittent-edit -p test_paths.py -v
```

Expect ten passing tests and these two lines.

```text
PASS approved move invoice.py -> fees.py, totals 3 13 33, old path absent
PASS deletion respected, draft retained, target unchanged
```

[The replay](paths.py) holds the draft outside both working trees. The first agent adds a fee to `invoice.py`. A second agent changes the branch while the first is offline.

| What the branch contains now | Action |
|---|---|
| One exact move to the expected regular file `fees.py` | Suggest the destination for review. Git can infer a rename, but cannot tell whether the files represent the same business rule. |
| No replacement | Keep the draft separately. Leave the deleted path absent. |
| Two identical copies, an edited destination, a link, an additional change or a new file under the old name | Hold for review. Leave every branch file unchanged. |

The fixture explicitly approves one known move. A trusted coordinator binds that decision to the original commit, current tip, both paths and draft digest. The replay checks them again, applies the fee in a separate clone and verifies that the diff changes only `fees.py`. A fresh checkout must return 3, 13 and 33 for quantities 0, 1 and 3.

[Git rename detection](https://git-scm.com/docs/git-diff) compares snapshots. Even a perfect match can represent a deletion and unrelated addition. The example tests a fixed, reviewed destination and synthetic bytes only. A real app must authenticate the reviewer and persist that decision outside the coding agent's control. The final [conditional ref update](https://git-scm.com/docs/git-update-ref) refuses a newer target even if the clean test already passed.

The saved draft lives only until this temporary fixture ends. In an app, save and verify a versioned copy outside the expiring sandbox before disconnect. This replay measures no hosted persistence or billing.

> Agent prompt: Run the rename and deletion cases. Explain why a byte-identical candidate still needs review. Show the assertion that keeps the newer target when the destination changes after tests.

## What if the source and tests moved to different directories?

Run with Git 2.28 or later and Python 3.10 or later from the repository root.

```bash
python3 benchmarks/intermittent-edit/tree_move.py
python3 -m unittest discover -s benchmarks/intermittent-edit -p test_tree_move.py -v
```

Expect five tests to pass.

```text
PASS conflict: held, new commits=0
PASS split: held, new commits=0
PASS lost: verified, new commits=1
```

[The two-file replay](tree_move.py) moves the fee calculation and its expected results into separate directories. It holds the entire change if another worker edited the expected results or chose a different destination. Only the exact reviewed mapping and bytes can advance the local branch. The fixture uses two fixed files in temporary repositories.

The final case drops the acknowledgement after a successful conditional Git update. The coordinator reads the target commit and checks all paths, modes and contents against the approved version. A mismatch leaves the outcome unresolved. It never repeats the update.

A Git ref gives this example one publication point. A mounted directory has a different contract. For a volume, write separate versions and verify every expected file before changing the application's current version. This test makes no volume calls.

> Agent prompt: Change only the expected-results destination. Confirm the source is untouched. Explain how the caller verifies a lost response without issuing a second write.

## Can a green test suite leave an old preview running?

Run from the repository root in Python 3.10+ with loopback access. No keys, cloud calls or model requests.

```bash
python3 benchmarks/intermittent-edit/preview.py
python3 -m unittest discover -s benchmarks/intermittent-edit -p test_preview.py -v
```

```text
3 cases passed on disk, HTTP 200 with 599 cents rejected
fresh preview, HTTP 200 with 0 cents and matching revision accepted
```

The listener loads the existing shipping fixture once. A separate process tests the saved edit. The first listener still charges $5.99 on a $50 order. The second loads the repaired file and returns zero. The reviewer requires the expected revision digest and the right quote. An application-provided marker is a freshness check, not an identity or security guarantee.

Both listeners bind only to loopback on temporary ports. The tests check cleanup after an interrupted review. This local fixture makes no claim about a provider's public tunnel, timeout or billing. Use only the supplied synthetic files.

Agent prompt: Explain why both previews returned HTTP 200. Keep the new revision but send the old price to the verifier and confirm the review fails.

## What if the archive or free inode count changes after preflight?

From the repository root, use a local Docker engine on a Unix socket, no DOCKER_HOST and a local `python:3.12-bookworm` image. The script never pulls an image.

```bash
bash benchmarks/intermittent-edit/archive_check.sh
```

[The check](archive_check.py) generates a small uncompressed ZIP in memory. It accepts exactly six known regular files under one directory. It compares the input with the approved digest, validates every name and checks the expected contents before writing. Only those checked bytes enter the private tree. This is a synthetic single-writer exercise with a fixed manifest. It accepts no external archives.

The network-disabled container has a read-only root and one disposable 12-inode filesystem. A second writer consumes the remaining entries after two files. The private tree is discarded while the other writer's files remain. A new preflight stops until that writer removes its files. A fresh attempt checks every file before renaming the complete directory on the same mount, then checks all six again.

```text
rejected equal-size replacement, wrong directory and changed content
ENOSPC after two files, blocks free, no published tree, other files intact
fresh retry verified 6/6 files
```

Agent prompt: Explain why passing a free-space check does not reserve file entries. Which result can a reader open after each attempt? The local mount does not measure hosted filesystem capacity.
