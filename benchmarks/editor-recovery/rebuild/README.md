# Will my coding agent still pass after its workspace expires?

An agent fixes a release picker that sorts strings and chooses `9.9` over `10.0`. The repair uses [packaging 25.0](https://pypi.org/project/packaging/25.0/) for version ordering. The patch survives replacement. The installed package does not.

## Run the check

Use Linux or macOS with Git and Python 3.12 or later, including pip and venv. Run in an empty directory. Setup downloads this repository and one hash-pinned, pure Python wheel.

```bash
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples/benchmarks/editor-recovery/rebuild
python3 -m pip download --only-binary=:all: --no-deps --require-hashes -r requirements.txt -d wheelhouse
python3 recover.py
python3 -m unittest -v test_recover
```

Expect six tests to pass and these lines.

```text
Same workspace: 9.9 -> 10.0, fresh process passed
Replacement: patch applied, packaging missing
PASS: packaging 25.0 restored offline, result 10.0
```

## What changes between attempts?

[The replay](recover.py) makes a synthetic Git repository and two temporary workspaces. It never edits a checkout you supply. Both attempts use the same interpreter version, initial commit, patch, dependency lock and expected version. The first runs the repair twice with separate processes. Then the script removes that workspace and advances the repository branch.

The second workspace checks out the recorded commit and applies the verified diff. The program must fail with the specific missing import before the install. An unrelated exception fails the check. The installer uses the prepared wheel directory, [required hashes](https://pip.pypa.io/en/stable/topics/secure-installs/) and no index or pip cache. The program must now return exactly `10.0`. The [tests](test_recover.py) also reject a zero exit with the old answer.

## What to keep outside the sandbox

Keep the original commit reachable, store the patch and its trusted digest separately, and retain the lock plus matching packages or a pinned image. For this synthetic example the caller holds the digest and the approved lock. A digest supplied alongside an untrusted replacement is insufficient. For native dependencies, match the OS, architecture and interpreter. Save untracked files separately.

A [Floo idle stop](https://getfloo.com/docs/guides/sandbox-performance#what-survives-between-commands) preserves the disk of the same unexpired sandbox. After termination, use a [new sandbox and saved inputs](https://getfloo.com/docs/guides/resume-a-coding-job-from-a-saved-patch). This local check uses no VM, memory snapshot, live server or hosted storage. It measures neither startup time nor cost.

**Agent prompt** Run the check. Explain why the patch applied even when the import failed. Identify the saved inputs that restored the result after the branch moved.
