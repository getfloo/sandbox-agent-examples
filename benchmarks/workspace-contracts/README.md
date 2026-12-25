# What does the next workspace actually receive?

[Recover the exact working tree after a week](week/). Check saved edits, deletions and untracked bytes against a fresh local checkout and model seven days of storage.

Start at the repository root. All inputs are synthetic. No account, provider key or hosted VM is needed.

## Recover one coding workspace per customer

[Run the restart and quota tests](recover/) with a temporary database and the published Python SDK. Check the original ID before a new name match can reach a customer.

## Transfer a package and check learner installs on Linux

With Bash, Docker and the local `python:3.12-bookworm` image:

```bash
bash benchmarks/workspace-contracts/linux.sh
```

The script refuses to pull an image. It uses two disposable containers with read-only roots, temporary storage and external networking disabled.

1. A trusted local Git repository exports only `packages/tax`. Its `Rate.py` fails a lowercase import. The corrected command returns 42. A second checkout applies an indexed diff and checks the link target, executable bit and submodule commit before running the command. Submodule contents come from a separate local repository. The file transport is enabled for the two synthetic submodule operations only. Never run these steps on untrusted input.
2. The second container builds two synthetic wheel versions and installs into 100 separate targets. After the final install, fresh Python processes import 50 copies of each version. No learner gets a live VM here. Directories in one container provide no security separation. The test checks package layout, not concurrent startup capacity.

The first container also tests a second revision. The package alone fails because it now imports `shared/fees/adjust.py`. Exporting that file from the same commit excludes its sibling and ignores an uncommitted edit. An overlay onto the old tree prints `47` but leaves both spellings of the renamed module. A fresh export has only `rate.py`, verifies the helper digest and prints `47`. Changing the helper fails verification before another run. The fixture uses a small local archive and measures no hosted transfer or storage.

## Recover a missing submodule commit

Run from the repository root with Bash and Git.

```bash
bash benchmarks/workspace-contracts/gitlink.sh
```

The controller creates two local repositories. CI has library revision one. A patch stages a gitlink to two, but the approved repository has advanced to three. The check leaves the old checkout untouched while two is missing. After a local fetch it restores exactly two. A retry reads the same revision without a second checkout. The controller accepts only the literal path `packages/tax/lib`. Use only the generated repositories. The script enables local Git file transport for these fixtures.

## Which edit reached the browser?

Use Python 3.12 with Playwright 1.58.0 and the matching Chromium installed, plus Node 22 or later.

```bash
python3 benchmarks/workspace-contracts/browser.py
```

The server binds an ephemeral port on 127.0.0.1. The browser stays on one page as Node replaces `message.txt` three times. The first and last edits require real directory events. Stop the watcher for the middle edit, then register it again and read the saved file once. Expect `first`, `offline`, `final` in order.

A path outside the fixture, a duplicate edit and an ID reused with different content leave the count at three writes and three browser updates. The server keeps edit IDs in memory. Only the watcher restarts. This test uses local temporary storage and makes no claim about events on a hosted mount or recovery after server exit.

## Check replacement inventory

```bash
python3 benchmarks/workspace-contracts/retire.py
```

Five tests exercise an application gate with synthetic IDs and trusted approval records. A missing machine, stale receipt or old copy without confirmed termination blocks admission. The records stand in for evidence from a trusted verifier and an authoritative inventory. This example neither verifies signatures nor enumerates provider caches. Serialize inventory changes with dispatch in a real controller.

## Check Python options before selecting a provider

With uv, setup can download Python and the SDK.

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/workspace-contracts/options.py
```

Four settings fail before transport. A domain allowlist reaches a local mock. The private SDK transport hook is version-specific. No identity, network route or hosted policy was exercised.

Agent prompt: Compare the data in a Git archive with the files recovered in CI. Identify the observed event and separate app checks from machine guarantees.
