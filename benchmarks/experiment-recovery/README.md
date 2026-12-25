# Which program survived the interruption?

## Recover an experiment from a durable decision log

Run this from the repository root with Python 3.10 or later.

```bash
python3 -IB benchmarks/experiment-recovery/restart.py
```

Expect these results.

```text
before commit: 2/4 retained, one row
after commit: 4/4 retained, retry returned the original decision
5 decisions, 3 accepted including baseline, final test 3/3
```

The controller changes an integer cutoff in a tiny Python program. Each attempt starts a fresh process. The controller records the trial ID, parent and candidate digests, rubric and validation fingerprint, score and decision. The same SQLite transaction saves the winning source. The test forces exit 31 before commit and 32 after commit but before acknowledgement.

The validation scores are 2, 3, 4, 4 and 3. A tie and a regression leave the first 4/4 winner intact. A retry with different code and a late result against a superseded parent both fail. Only the final program sees the separate three-case test set. Reusing those cases for selection would bias the final score.

This local demonstration serializes scoring in one transaction for a small, fixed workload. It removes the temporary database at the end. For longer work, run the candidate outside the transaction, store its output privately and check the parent again when recording the decision. The application must provide durable storage and recovery. A decision can be recorded once even if evaluation had to run twice.

## Grade one patch twice without mounting the answer key

Use Git, Python 3.10+ and Docker running local Linux containers. Verify the engine is local before running. Download the pinned public Python image first if it is absent.

```bash
ref=python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3
docker image inspect "$ref" >/dev/null 2>&1 || docker pull "$ref"
python3 -IB benchmarks/experiment-recovery/grade.py
```

Expect these results.

```text
attempt 1: fresh directory, 3/3
attempt 2: fresh directory, 3/3
rejected full export, stale attempt, changed rubric, missing and duplicate cases
```

The synthetic Git commit contains both the program and the answers. The caller selects only the original program from that commit and applies the same fixed patch twice. Each run uses a new network-disabled container with a read-only root and a temporary work directory. The container checks that its directory is empty before leaving a marker. It receives source and case inputs over stdin. It never receives the Git history, grading code or expected answers. The caller scores returned predictions against its own case IDs and binds each result to the attempt and definition.

This is a test of a trusted fixed patch. Inputs are visible to the program. No live Floo machine, arbitrary submission, private dataset or model is involved.

Agent prompt: Identify the last committed program after each crash. Explain why a late score cannot replace it, which files reached the candidate, and why passing the same three cases twice counts as two attempts.
