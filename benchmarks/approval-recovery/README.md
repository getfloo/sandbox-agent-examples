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
