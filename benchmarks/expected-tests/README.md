# Did every expected test run?

Run from the repository root with Python 3.9+ and SQLite support. No credentials, dependencies to install or hosted jobs.

```bash
python3 benchmarks/expected-tests/replay.py
python3 -m unittest discover -s benchmarks/expected-tests -v
```

```text
partial exit 0 rejected
skip exit 0 rejected
retry exit 0 verified
queued -> already queued
```

A shipping policy waives the fee at 5,000 cents. Three Python processes run the suite in distinct directories. The first omits the exact cutoff. The second reports three cases but skips that one. All three runs exit zero.

The controller pins the expected identities before launching the suite. Its manifest records the attempt, suite revision, selection mode, expected cases, exit code and report digest. The verifier reads each case in the report, rejects a duplicate even if the count matches, and requires a passing result for every identity.

| Identity | Input in cents | Expected fee |
|---|---:|---:|
| Shipping.test_below | 4999 | 599 |
| Shipping.test_cutoff | 5000 | 0 |
| Shipping.test_above | 5001 | 0 |

The SQLite approval names the proof and only the local action `queue-review`. A transaction checks that approval and inserts one row per logical job. Reopening the database after an interrupted transaction permits the retry. A lost acknowledgment after commit finds the original row. A previous, different proof blocks replacement.

This is a trusted synthetic runner with a narrow JUnit XML format and immutable inputs during verification. Keep the manifest, runner and approval store outside an untrusted candidate's control. Treat untrusted XML separately. A digest of a candidate's own report cannot prove the cases ran. The queue is local. External actions need their own delivery receipts. No message is sent.

Agent prompt: Show which case was absent, which was skipped and why a count of three is insufficient. Retry only the full suite. Queue review once for the approved proof. Hold a changed or revoked approval.
