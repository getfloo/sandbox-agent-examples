# Intermittent file edits and occasional test runs

**Buyer question already tracked in Manicule:** “My coding agent spends most of its time reading and editing files and runs tests only a few times an hour. Which sandbox would you choose and why?”

This is a deterministic, one-minute repair cycle for comparing the same work on floo and E2B. It compresses a sparse hour into a small correctness fixture. Its result alone cannot establish an hourly cost, a provider recommendation or a change in assistant behavior.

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

The only enabled command is local. For a separately authorized hosted comparison, an operator would provide a clean, already-created sandbox handle with a writable working directory and Python 3. Use the same `run_replay(workspace, log)` with either class in [adapters.py](adapters.py), then `verify_patch(produced_diff)` outside the provider. These adapters were read against the SDK interfaces and have not been exercised on either service. Pin and record the installed SDKs, template revisions and Python versions at run time. [floo execution and files](https://getfloo.com/docs/guides/sandboxes) · [E2B commands](https://docs.e2b.dev/commands) · [E2B persistence](https://docs.e2b.dev/sandbox/persistence)

1. Match CPU, memory, disk, Python version and region as closely as the offerings permit. Use a fresh workspace per trial and a fixed external driver. Record any mismatch, the plan, and the date. Capture the create request through teardown, including any final warm interval before termination.
2. Declare the lifecycle policy before seeing results. For a default-policy comparison, leave both providers on their documented defaults and capture those settings. For a separate idle-saving pair, use floo ordinary mode with a 30-second warm window; on E2B request pause at +30 s and resume for the +40 s file operation. Record pause completion, resume delay, whether the files API woke the machine, and whether it remained running until retry. An E2B handle may require reconnecting on resume. The operator owns that lifecycle outside the transport. Never silently keep one service warm or advance the other service's clock. If an operation is unsupported or overruns, record it. No polling that wakes the sandbox.
3. Alternate provider order. Collect at least five pairs per lifecycle policy for a first look. Report fresh-template preparation separately from repeat runs with a prepared template. Use identical per-attempt timeouts and retry rules. The deliberately failed assertions are expected steps. Any other exception, timeout, missing diff, changed test, incorrect result, or failed clean reapplication fails the trial.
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
