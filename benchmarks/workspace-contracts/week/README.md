# Keep a project between two runs

Run from the repository root with Git and Python 3.10+ on macOS or Linux.

```bash
python3 -B benchmarks/workspace-contracts/week/check.py
```

Expect 10 passing tests and these two storage estimates.

```text
5 GB, 168h model | Floo 0.03579 credits | Modal allowance available $0.00 | exhausted $0.09645
5 GiB, 168h model | Floo 0.03843 credits | Modal allowance available $0.00 | exhausted $0.10356
```

The local writer saves a Git bundle, changes a tracked file, deletes another and adds an untracked binary. The controller records the owner, base commit and each relative path, byte count and SHA-256 outside the saved tree. It verifies a second copy before removing the writer. A fresh checkout restores the 258 bytes in a new tree. Overlaying the changes on the base would resurrect the deleted file.

The seven negative cases leave the destination absent. They cover a different owner, wrong commit, missing or extra file, same-size edit, truncation and a symlink. This fixture assumes trusted, stationary local directories. It checks regular file content only. Real applications must authorize the reader, stop writers and protect the receipt independently. See [Floo files and volumes](https://getfloo.com/docs/guides/sandbox-files#write-to-a-volume) for the hosted commit step.

The model uses one constant copy, chargeable bytes divided by 2^30, and 168/730 of a month. [Floo](https://getfloo.com/pricing#pricing-schedule) lists 0.0334 credits per GiB-month. [Modal](https://modal.com/pricing) includes 1 TiB per month for Volumes, then charges $0.09 per GiB-month. The two Modal columns assume all or none of the copy fits in the remaining allowance. The shared month length is a modeling assumption. Add subscriptions, compute, extra copies, operations and transfer separately.

No network, provider, real project, 5 GB transfer or week-long wait is involved.

Agent prompt: Recover the saved edits in a fresh checkout. Reject a stale base or a changed binary before publishing. Explain which bytes the seven-day model counts.
