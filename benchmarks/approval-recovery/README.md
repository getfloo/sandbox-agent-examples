# Recover an approved report after a lost acknowledgement

Compare two spreadsheet exports, wait for a reviewer and deliver one exceptions report. Stop the program after the mock destination commits the report but before the app records success. A fresh worker finds the matching receipt and finishes the job.

## Run locally

Use Git and Python 3.10 or later. The fixture uses the standard library, two temporary SQLite files and synthetic CSV data. It sends no notifications.

```sh
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
python3 benchmarks/approval-recovery/replay.py
python3 -m unittest discover -s benchmarks/approval-recovery
```

The replay prints:

```text
reconciled
complete
PASS: 3 exceptions, 1 receipt, 0 duplicate deliveries
```

[The comparison](reconcile.py) takes two CSV strings with unique alphanumeric IDs and integer cents in one currency. It returns the contents of an exceptions CSV. Row B differs by one cent, C is missing on the right and D is missing on the left. Duplicate IDs stop the job.

## What survives an hour of review?

A [coordinator](replay.py) saves the report and binds approval to its owner, job, revision and content digest. The simulation skips the clock wait. A new report revision needs a new decision, even if its bytes match. The dispatcher runs in a new process and working directory. Exit 75 simulates losing the acknowledgement. The next process checks the destination by owner, job and revision. A conflicting receipt stops recovery.

On [Floo](https://getfloo.com/docs/guides/save-a-sandbox-checkpoint-before-timeout), keep the report and approval outside the test VM. End the VM while waiting if the next step can start from the saved file. Include storage and any active worker in your budget.

## Permission and retry limits

The local grants model an application decision. In an app, derive the actor from authenticated identity and check the current grant on every attempt. Keep destination credentials with the dispatcher. Give the analysis job only the selected inputs. The fixture does not enforce operating system isolation or verify hosted permissions.

The two SQLite files model separate commits on one machine. The example holds a local write lock across a local insert. For a remote destination, use a durable outbox and a destination-enforced idempotency key. If the outcome is unknown and the destination offers no receipt lookup or deduplication, stop for reconciliation before retrying. A new approved revision can produce a new delivery.

## Agent prompt

> Run the recovery tests. Change one input after approval. Show that the old approval cannot authorize the new revision. Do not send anything or use a provider account.

## Can two workers retry the same approved tool call?

Run the four [dispatcher tests](test_dispatch.py) from the checkout root. Each worker opens its own SQLite connections. A barrier releases both workers together.

```sh
python3 -m unittest discover -s benchmarks/approval-recovery -p test_dispatch.py -v
```

| Event | Required outcome |
|---|---|
| The trusted app revokes the dispatcher's grant after review | Delivery stops before writing a receipt, even with a grant for the next week. |
| Access expires after the destination commits but before the app records success | No reconciliation until access returns. The next authorized attempt records the existing receipt. |
| Two workers start the same action | One delivers, the other sees completion. |
| Two workers retry after the acknowledgement is lost | One reconciles, the other sees completion. The mock holds one receipt. |

The coordinator checks both the role and a current grant for the actor, owner and job. Approval covers a specific report revision. Keep grant administration outside the agent's tools. Revocation applies to later attempts and cannot undo a delivery already in progress.

SQLite serializes these local writers with an immediate transaction. For a remote API, keep the claim transaction short, recheck access before dispatch and require a destination that can deduplicate the action or show a receipt. This fixture cannot prove a remote API's behavior.

## What if the destination cannot return a receipt?

Use Python 3.10+ on Linux or macOS with SQLite. From the repository root, run once with a new output directory.

```bash
python3 benchmarks/approval-recovery/unknown.py --save approval-evidence
python3 benchmarks/approval-recovery/wait_cost.py
python3 -m unittest discover -s benchmarks/approval-recovery -v
```

```text
before unknown writes 0 after audit unknown
after unknown writes 1 after audit confirmed
```

The trusted controller saves one immutable snapshot for this job before it starts a child. The snapshot includes owner, job, action, destination, revision, report bytes and checksum. A revision change cancels the approval even when the bytes match. A new approval cannot clear an unresolved attempt.

The local dispatcher stops its own child before or after a plain append. A fresh interpreter sees the same unknown outcome both times. The mock inbox would accept duplicates. The controller refuses another attempt in both cases.

Inspect `approval-evidence/after/mock-inbox.jsonl` and the `attempt` table in each `controller.db`. Only the test observer reads the inbox. It supplies the matching record as a trusted manual audit in the second case. The first stays on hold. A missing record never proves the action failed.

This models one logical operation in a trusted local directory. Authorization is checked at reservation. Revocation cannot recall an in-flight operation. Protect the controller and audit interface separately in an app. Only accept evidence obtained independently from the destination. Never treat a copy of the original request as evidence of delivery. No provider VM, credentials or network calls are involved.

### What does an hour of approval cost per confirmed job?

[Published Floo rates](https://getfloo.com/pricing#pricing-schedule) drive a separate model. For 100 jobs, 90 confirmed, each path runs two 300-second steps at one vCPU and 512 MiB. A small VM held through review uses the 0.25 vCPU floor for 3,600 seconds instead of five. Both paths end with another five warm seconds. Both store one 4 MiB checkpoint per job for one month with one write and one read.

| Path | Compute and Storage credits | Credits per confirmed job |
|---|---:|---:|
| End after five warm seconds, use a fresh VM | 0.89415701 | 0.00993508 |
| Same VM attached throughout review | 2.76655284 | 0.03073948 |

The ten uncertain jobs still count toward usage. If none are confirmed, the unit cost is undefined. The clock, job sizes and outcome counts are assumptions independent of the tiny local report. Add startup, other file storage, transfer, the app, database, worker, model calls and any investigation costs. Set `extra_busy_seconds` in `model()` to budget extra full-CPU time per job. Subscription fees and included credits are separate. Starter permits a single small VM at a time with a one-hour lifetime. Only the split run fits that lifetime.

Agent prompt: Compare both controller records and explain why an interrupted worker gives no evidence of delivery. Check the report revision against the independent audit. Leave any unresolved action on hold.

## Can a late audit confirm an older revision?

Run from the repository root with Python 3.10+ and SQLite on Linux or macOS. Use a new output directory.

```bash
python3 benchmarks/approval-recovery/late_audit.py --save audit-evidence
python3 -m unittest discover -s benchmarks/approval-recovery -p test_late_audit.py -v
```

```text
revision 1 confirmed, revision 2 unapproved, 1 audit, 1 mock write
```

The original report says 401 cents. A correction changes the input to 402 cents after the mock append. The audit arrives twice. It must match the frozen dispatch record. Confirmation and the audit event commit together in `audit-evidence/controller.db`. The current approval stays untouched. An existing grant for revision 2 also survives, but the original job cannot send again. A deliberate correction would need a separate authorized action.

This fixture trusts its local auditor and models one logical write. In a deployed app, verify the destination evidence independently and restrict the audit operation to an authorized caller. The event ID alone proves nothing. A second event with a different ID or payload needs investigation. No real notification is sent.

Agent prompt: Inspect the current, attempt and audit tables. Confirm the older delivery without changing the newer approval. Compare the one mock inbox row with the original bytes.

## Can two owners reuse a correction ID?

In a fresh checkout run these commands from the repository root with Python 3.10+ and SQLite.

```bash
python3 benchmarks/approval-recovery/corrections.py --save correction-evidence
python3 -m unittest discover -s benchmarks/approval-recovery -p test_corrections.py -v
```

```text
same correction ID, 2 owners, 2 queue entries, 0 external sends
```

North and south both use `correction-7` for revision 2 of `week-7`. Even the report bytes match. The controller takes the owner from a synthetic authenticated actor, checks the current recipient and binds the approval to the full report. It enforces uniqueness on (owner, action ID) and (owner, job, revision). Changing either the ID for an approved revision or the revision for a used ID fails.

Inspect `correction-evidence/corrections.db`. The local transaction checks the current grant and records one outbox row per owner. A real app must authenticate the actor, protect the ledger and check access again before sending. This fixture stops at the queue. It assumes the prior delivery was resolved. Hold unknown previous outcomes until reconciliation.

Agent prompt: Compare both snapshots and identify why the same correction ID cannot transfer the north approval to south. Change the revision and show that a new action needs a fresh approval.

## What if approval is withdrawn after queueing?

From the repository root, use Python 3.10+ with SQLite and a fresh output directory.

```bash
python3 benchmarks/approval-recovery/queued.py --save queue-evidence
python3 -m unittest discover -s benchmarks/approval-recovery -p test_queued.py -v
```

Expect `2 queued, north revoked, south admitted once, 0 external sends`. Inspect the outbox and decisions tables in `queue-evidence/queue.db`. The reviewer's withdrawal and dispatcher admission compete for one decision per owner and action. Only a fresh admission can authorize the next step. A late withdrawal returns the existing decision. The fixture stops there. An external destination still needs a stable idempotency key and receipt reconciliation.

Agent prompt: Race the two transactions. Show that a decision for one owner cannot block another owner with the same action ID.
