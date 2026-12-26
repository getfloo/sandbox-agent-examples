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

## Can I recover a staged fix after an agent undoes it on disk?

With Git and Python 3.10 or later on macOS or Linux, run this from the repository root.

```bash
python3 -B benchmarks/workspace-contracts/week/index_recovery.py
```

The [replay](index_recovery.py) generates 1,024 files totaling 4,718,592 bytes. It changes four bytes, stages the fix, restores only the working file to its original bytes and adds an untracked review note. [Git diff](https://git-scm.com/docs/git-diff) against HEAD returns zero bytes. The next commit would still contain the fix.

The controller saves the staged diff and the working diff separately, plus the one approved note. It keeps the base commit available in a separate repository and the approved digests in a separate receipt. After removing the original checkout, it [applies the first patch to the index and working files](https://git-scm.com/docs/git-apply) and the second to the working files only. It verifies the staged Git tree and the complete working file list and contents before publishing the new directory.

Expect `fix!` in the index and `0193` on disk. A second delivery verifies the accepted checkout. Fifteen negative cases cover a lost receipt, missing checkpoint, missing, truncated or changed parts, interruption between patches, a missing restored file, a replaced index and a leftover ignored by Git. A damaged published checkout blocks recovery in place.

Use only the generated fixture. It assumes a trusted base, trusted receipt, one writer, ordinary files and a local same-filesystem rename. It checks regular file bytes and paths. Empty directories, working-file modes, links, permissions and submodules need separate checks. Never export every ignored file. Keep credentials out of the checkpoint.

At [Floo list rates](https://getfloo.com/pricing#pricing-schedule), 1,000 extra copies of the 4.5 MiB payload for one month use 0.146777 storage credits. For one copy, that equals 10.06 seconds at one full vCPU and 512 MiB. This gross comparison excludes patch and receipt storage, Git metadata, the shared base, startup, transfer, file operations and plan fees. It measures no restore latency or hosted savings. Patch byte counts depend on the Git format.
