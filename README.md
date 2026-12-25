# floo sandbox examples and benchmarks

Runnable examples, fixed inputs, and the artifacts behind sandbox comparisons.

[Give ten coding agents separate Git branches](benchmarks/branch-reuse/). Install Python and Node packages once, verify the cache and rebuild only the branch that changed its locks.

[Retry a morning briefing after midnight](benchmarks/morning-briefing/). Verify the approved notes and save one report across processes.

[Resume a personal shortlist with LangGraph](benchmarks/worker-recovery/). Reopen a saved review in a new worker after the original process and directory are gone.

[Reconcile Excel duplicates and measure a short Linux test](benchmarks/workload-fit/). Check exact workbook rows, process memory, native dependencies and crash artifacts.

[Recover a winning program and grade the same patch twice](benchmarks/experiment-recovery/). Interrupt a controller on both sides of a commit and keep expected answers outside disposable task containers.

[Let an agent read one report](benchmarks/report-access/). Check what the SDK sends and deny other operations before contacting the API.

[Build an image and test a Postgres migration with Docker Compose](benchmarks/disposable-compose/). Confirm the failed attempt and the clean retry both release their local resources.

[Test an external pull request](benchmarks/external-pr/). Check read-only inputs, cancellation, bounded ZIP reports and separate approval for integration.

[Check SDK compatibility before the first run](benchmarks/sdk-preflight/). Reproduce two version errors and verify Python and Node output locally.

[Check Aider editor saves](benchmarks/aider-watch/). Compare file notifications with polling and inspect which revision reaches the prompt before calling a model.

[Keep a Python variable across smolagents steps](benchmarks/smolagents/). Run two fixed steps through the Floo SDK and a mocked service. Cancel a slow step and restore one checked value after interpreter loss.

[Reconnect to a Jupyter kernel](benchmarks/kernel-replay/). Compare an unsaved DataFrame with a verified CSV after a kernel restart.

## Intermittent coding workload

```sh
python3 benchmarks/intermittent-edit/replay.py
```

Python 3 and Git are required. The local run takes about one minute, needs no credentials, and emits JSON lines. It reproduces a failing test, rejects a wrong patch, edits the saved workspace after an idle interval, and verifies the final patch again in a clean directory.

[Check the published OpenCode charges](benchmarks/intermittent-edit/repair-cost/). Recompute four always-attached estimates and audit a separate settled batch with retries.

[Check two short Python tests and a model wait](benchmarks/intermittent-edit/TWO-BURSTS.md). Compare default and tuned idle timers and find when a separate worker uses less compute.

For a five-minute session with 85% wait time, use the [1,000-session review protocol](benchmarks/intermittent-edit/REVIEW.md).

[Protocol and fixture](benchmarks/intermittent-edit/) · [Raw local events](benchmarks/intermittent-edit/artifacts/local/events.jsonl) · [Artifact contract](benchmarks/intermittent-edit/artifacts/README.md)

**Status:** The artifact here proves the local fixture works. There are no hosted results or measured cost savings in this release. It does not reproduce the 65% figure in the launch article.

## Pydantic AI recovery

[Restart a DBOS workflow](benchmarks/dbos-replay/) after a completed model call. Count which steps run again with a local model and Postgres.

## Private LangGraph runs

[Restart a review with Postgres](benchmarks/tenant-checkpoint/). Two people use the same label and a third loses access before a fresh worker resumes the reviews.

## LangChain tool discovery

[Reopen an app shortlist](benchmarks/langchain-inventory/) with the released Floo tools or LangChain's built-in MCP adapter. Run each in a separate environment and check what happens when another app takes the same name.

## LangChain Deep Agents

[Verify a report through FlooSandbox](benchmarks/tool-receipt/deep-agents/). Upload two files, run a fixed Python script and reject stale output with the released backend and a local service double.

## Coding agent reconnect

[Rebuild a coding agent's Python environment](benchmarks/editor-recovery/rebuild/) from a saved commit, patch and verified wheel after the first workspace disappears.

[Query a real language server](benchmarks/editor-recovery/) after the HTTP client disconnects, after clangd restarts and after a worker exits with an unfinished job.

[Catch a stale preview after tests pass](benchmarks/intermittent-edit/#can-a-green-test-suite-leave-an-old-preview-running) with a local HTTP request.
[Check a replacement preview link and reviewer access](benchmarks/intermittent-edit/handoff/) with the same build at two addresses.
[Estimate the cost of polling a preview](benchmarks/intermittent-edit/polling/) with real local requests and a simulated hour.

[Reconcile a conflicting draft in two Git clones](benchmarks/intermittent-edit/#what-if-another-agent-edited-my-file-while-i-was-offline) and count file paths separately from payload bytes.

[Recover a draft after a rename or deletion](benchmarks/intermittent-edit/#what-if-another-agent-renamed-or-deleted-my-file) without recreating the old path.

## Package mirror

[Inspect the outbound settings](benchmarks/package-mirror/) of a Python SDK request and try two mock destinations offline.

## Browser evidence

[Verify a screenshot and its Playwright trace](benchmarks/browser-evidence/) after the browser closes. Hide partial transfers and reject artifacts from older attempts.

[Cancel a browser download](benchmarks/browser-evidence/#can-a-retry-reuse-the-cancelled-profile) and verify a clean retry, private trace and access checks after the browser exits.

[Time the first correct preview](benchmarks/browser-evidence/preview/) in offline Chromium. Check three browser profiles before sharing the link.

[Recover a browser approval](benchmarks/browser-evidence/approval/) after a three-hour simulated wait. Check two tabs, a lost reply, a fresh login and one recorded decision.

## Resumable CPU rollouts

[Run and verify the local CPU rollout example](benchmarks/cpu-rollouts/). Interrupt a batch after a worker returns, resume from SQLite, and verify that each episode contributes one grade. The example includes expected zeros, rejects invalid outputs and uses only the Python standard library.

[Compare 24 individual evaluations with six groups of four](benchmarks/cpu-rollouts/#how-many-cpu-evaluations-should-share-one-start) after one lost response.

[Replay one lost CPU result with three checkpoint intervals](benchmarks/cpu-rollouts/#how-often-should-a-cpu-worker-save-its-scores). Recover only missing scores and price repeated work.

[Regrade a saved batch with two workers](benchmarks/cpu-rollouts/#can-cleanup-run-while-two-workers-regrade-a-batch) while protecting active readers from cleanup.

[Reconcile a failed grader and its retry](benchmarks/cpu-rollouts/#what-did-each-customer-job-cost-after-a-grader-crashed) by customer and compare the same VM time on three providers.

## Approval after a spreadsheet reconciliation

[Recover an approved report without a duplicate delivery](benchmarks/approval-recovery/). Run a local CSV comparison, stop after a mock destination saves the report, and restart in a fresh Python process. Check that an edited report and a different user's delivery request both fail.

## Burst capacity and cost per successful job

[Dispatch ten evaluations after a model reply](benchmarks/burst-queue/#how-can-an-app-retry-one-of-ten-evaluations). Check a blocked-network request with the real Python SDK and reopen the app’s result ledger after every simulated sandbox is gone.

[Model a burst of 100 jobs](benchmarks/burst-queue/). Set aside worker capacity, charge for failed attempts and check when the last job finishes versus when the final VM detaches. The calculator uses synthetic durations and Floo credit rates.

[Time ten static builds and verify the edited pages](benchmarks/burst-queue/site-build/). The caller checks the actual HTML and withholds the bundle if one process returns stale bytes.

[Verify the last correct Python result](benchmarks/burst-queue/#how-long-until-all-100-python-results-are-correct) across 100 local jobs. Compare a separate queue simulation with and without retries.

[Separate create throttling from available slots](benchmarks/burst-queue/#why-throttle-creates-when-there-are-free-slots) and check how a lost reply affects retries and attribution.

## Durable coding experiments

[Recover a patch decision](benchmarks/selection-journal/) after the coordinator stops. Two candidates target one base revision. Only one wins, even when both improve the validation score.

## Check an agent's tool result

[Run an OpenAI Agents SDK tool with a scripted model](benchmarks/tool-receipt/). Four identical success messages produce one verified report. The SDK runs locally with no API keys.

[Check a web app while a shell tool runs](benchmarks/tool-receipt/#can-the-web-app-still-answer-while-a-shell-tool-is-running). A synthetic customer can poll their report while the shell waits.

[Recover an interrupted OpenAI Agents tool call](benchmarks/tool-receipt/#what-if-the-tool-saved-a-file-but-the-reply-was-lost). Reconnect by identity, check the receipt and restore it from a local snapshot with the released Floo adapter.

## Long jobs and file errors

[Price a nightly job](benchmarks/long-job/#what-does-one-five-minute-job-each-night-cost) with retries, warm time and retained state.

[Restart an interrupted export](benchmarks/long-job/) without accepting a partial file. Check three Python SDK errors offline and price a 30-minute wait.

[Race two coordinators while the first worker stays alive](benchmarks/long-job/#what-if-the-original-worker-is-still-alive). Check ownership before publishing and replay a lost acknowledgment.

[Replay a late CSV upload](benchmarks/long-job/#can-a-late-upload-replace-an-accepted-report) and check which report the customer can download.

[Resume a two-part CI upload](benchmarks/long-job/#can-cleanup-race-an-interrupted-upload) and race cleanup against publication.

## Check a failed command and verify complete test output

[Run the local command replay](benchmarks/command-result/). Catch a misleading PASS line, a timeout, a missing reply and a changed byte outside the returned log tail.

## Verify that every expected test ran

[Replay a filtered suite, a skipped test and an approved retry](benchmarks/expected-tests/). All three exit zero. Only the complete suite qualifies for the local review queue.

## Private document jobs

[Reconcile two local ledgers offline](benchmarks/laptop-only/). Check selected inputs, a 50-cent difference and a strict no-export rule using synthetic data.

[Check 200 synthetic PDFs](benchmarks/private-pdf/) with four local slots, duplicate invoice numbers across customers and one truncated result. [Test access changes before export](benchmarks/private-pdf/#can-i-release-the-complete-export) with a separate two-owner fixture. [Read a rotated scan between two text pages](benchmarks/private-pdf/mixed/).

## Seeded database integration

[Run a local app and PostgreSQL](benchmarks/seeded-postgres/) to catch a migration that fails on old data, verify the corrected response and check two overlapping attempts with the same request ID.

## Reproducible analysis and delivery

[Repeat the NIST Norris fit](benchmarks/calibration/) in clean Python environments and reject a changed observation before fitting.

[Check a bounded export](benchmarks/export-stream/) before handing a customer the result. The 2 GB case uses arithmetic only.

## Verify a job before accepting its result

- [Run Chromium twice, install a locked wheel offline, and check resource failures](benchmarks/runtime-checks/).
- [Check a language server across a failing and passing build](benchmarks/editor-recovery/#can-one-language-server-follow-two-builds).
- [Allocate a failed attempt and retry to the same customer](benchmarks/intermittent-edit/repair-cost/#can-i-charge-failed-attempts-to-the-right-customer).

## Which workspace receives the result?

- [Transfer a package, check a real watcher event and test replacement inventory](benchmarks/workspace-contracts/).
- [Recover 1,000 CPU grades after a lost acknowledgement](benchmarks/cpu-rollouts/#what-if-the-acknowledgement-disappears-after-a-retry-commits).

## Verify a job before cleanup

[Run the local checks for terminal signals, logs, signed reports, SQLite, Rust builds and scheduling](benchmarks/job-boundaries/). [Test a disposable app and seeded Postgres together](benchmarks/seeded-postgres/).
