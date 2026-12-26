# What does the next workspace actually receive?

[Recover the exact working tree after a week](week/). Check saved edits, deletions and untracked bytes against a fresh local checkout and model seven days of storage.

Start at the repository root. All inputs are synthetic. No account, provider key or hosted VM is needed.

[Check a Capy dock wake locally](dock/). Verify the old files and new launch credentials against a mock provider.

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

## Does the selected archive contain the reviewed bytes?

From the repository root with Bash, Git and tar, run the synthetic export locally.

```bash
bash benchmarks/workspace-contracts/package_files.sh
```

[Git archive attributes](https://git-scm.com/docs/git-archive#_attributes) can omit a file or substitute text. The test resolves the exact spelling in the commit before export. It catches a missing rate and a rewritten label, then reads the two approved regular files directly by commit and path. It recovers 42 despite an uncommitted edit to 500. Replacing just the label fails verification. This example uses generated inputs and a fixed list. Respect intentional export exclusions. Only send files approved for transfer.

## Recover a missing submodule commit

Run from the repository root with Bash and Git.

```bash
bash benchmarks/workspace-contracts/gitlink.sh
```

The controller creates two local repositories. CI has library revision one. A patch stages a gitlink to two, but the approved repository has advanced to three. The check leaves the old checkout untouched while two is missing. After a local fetch it restores exactly two. A retry reads the same revision without a second checkout. The controller accepts only the literal path `packages/tax/lib`. Use only the generated repositories. The script enables local Git file transport for these fixtures.

The second checkout has a clean library at the pinned revision with `deps/rates` missing. The script checks the expected parent, nested commit and local source, restores only that path and skips the newer branch tip. A second call skips the checkout. A local draft blocks recovery without losing the edit. Use an independently approved source and a fresh checkout for real CI.

## Which edit reached the browser?

Use Python 3.12 with Playwright 1.58.0 and the matching Chromium installed, plus Node 22 or later.

```bash
python3 benchmarks/workspace-contracts/browser.py
```

The server binds an ephemeral port on 127.0.0.1. The browser stays on one page as Node replaces `message.txt` three times. The first and last edits require real directory events. Stop the watcher for the middle edit, then register it again and read the saved file once. Expect `first`, `offline`, `final` in order.

A path outside the fixture, a duplicate edit and an ID reused with different content leave the count at three writes and three browser updates. Next a Node process exits with code 23 after replacing the file and before acknowledging the edit. A new process and a new browser page recover `saved` by scanning the retained file. A duplicate request and an ID conflict produce no write. A real event renders `newer`. Replaying the old ID again leaves `newer` intact.

The controller uses one writer, two synthetic edits and one local file containing both the content and edit IDs. A rename makes them visible together. This tests process exit only. It gives no power-loss durability, cross-writer coordination, preserved browser session or hosted mount guarantee. A production app needs bounded receipt retention and a conflict policy.

## Keep a working package during a failed upgrade

Run from the repository root with Python 3.12 and pip. The script builds its own synthetic wheels and installs them with the index disabled.

```bash
python3 -IB benchmarks/workspace-contracts/upgrade.py
python3 -IB benchmarks/workspace-contracts/race.py
```

Version 2.0 installs but returns 41 instead of 42. A second installer exits with code 31 after writing 2.1. Both times a fresh interpreter still gets 42 from version 1.0. Only a successful retry switches A to 2.1. The test compares every file in B’s target and the shared wheel directory with its original digest.

This example assumes a single writer per learner. It replaces a small file that names the active install on the same filesystem. It uses temporary directories on one machine, with no isolation between local users. It checks process interruption, not disk loss or power failure.

[race.py](race.py) adds a separate two-writer case. Two pip installs use private directories and both pass before either tries to switch the same learner's active target. SQLite updates the pointer only if its revision still matches. Here 2.2 commits first. The delayed 2.1 result loses, and a repeated 2.2 commit finds one activation. The revision check accepts the first valid writer, regardless of version ordering. A fresh process checks each learner. B and the shared wheels must be unchanged.

The script separately models a class with 100 passing results at [Floo rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing). Each attempt uses 10 seconds for the learner's work. Common setup takes 50 seconds, either in every attempt or once in a separate build. Count one full vCPU during that work and five more warm seconds at 0.25 vCPU per VM, all with 512 MiB. A failed attempt uses the same time as a pass.

| Attempts | Repeat setup, VM credits | Build once, VM credits | Build once per passing result |
|---|---:|---:|---:|
| 100 | 0.09010417 | 0.01794271 | 0.00017943 |
| 110 | 0.09911458 | 0.01966146 | 0.00019661 |

These are assumed billed seconds including startup. Extra build or restore time, storage, worker, app and plan fees are outside the model. No hosted timings or bills were collected.

## Check replacement inventory

```bash
python3 benchmarks/workspace-contracts/retire.py
```

Thirteen tests check an application controller. Two SQLite connections reproduce an old warm machine arriving after the first inventory check. The controller rereads policy and inventory in the transaction that records the job. A pending create, changed approval or unconfirmed termination blocks it. After confirmation the retry finds one admission.

A separate case hashes two fixed Python programs. Only the approved bytes run and print `patched`. The replay uses synthetic inventory and trusted records. It cannot verify a hosted image, enumerate provider caches or guarantee remote execution after a crash. Record creates before requesting them, reconcile lost replies and recheck authorization at the executor.

A second transaction checks the original admission when an executor claims the job. Revocation followed by reapproval, a replacement with the same image and a new pending create all invalidate the old handoff. A lost claim reply returns `reconcile`. The SQLite transaction cannot make a subsequent remote call atomic or prevent a later policy change.

Run this additional mock with uv. Setup may download the pinned client.

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/workspace-contracts/inventory.py
```

[inventory.py](inventory.py) exercises Python SDK request serialization against a fake service. Replacing tags removes the old copy from the class filter. Listing the app returns three handles. The controller asks to terminate only the owned old ID, preserving the new one and another class. All inventory and termination responses are simulated.

## Recheck a signed approval and a temporary input grant

Use Python 3.12 and OpenSSL 3 or later on Linux or macOS. Run from the repository root.

```bash
python3 -IB benchmarks/workspace-contracts/dispatch.py -v
```

Thirteen local tests use temporary keys, a synthetic [image index](https://github.com/opencontainers/image-spec/blob/v1.1.1/image-index.md) and a saved JSON response. OpenSSL signs the index reference, policy revision, Linux architecture and selected manifest digest together. The example requires exactly one matching platform. A different entry in the same index needs its own approval. The fixture checks only these fields and synthetic payloads. It does not validate a complete OCI image or establish what CPU a host runs.

The controller checks the job, attempt, machine, bucket, key, digest and expiry before reading and before starting the fixed consumer. Expiry at the read boundary prevents the read. Expiry during staging discards the copy. Renewal needs a new grant and a fresh copy. Only the approved input reaches the consumer, which returns 42 cents.

When the machine changes during a read, the old copy is discarded. Extending the old grant's expiry still permits zero starts. A new grant bound to attempt 2 and its machine requires a fresh read. The test observes two reads and one start across both attempts. Another bucket with the same key and bytes is refused before reading.

This is a single local controller with a synthetic clock. It signs an approval statement. It never pulls an image, issues cloud credentials or calls a private API. Separate directories here provide no security boundary. A real executor must enforce the current decision at launch. Expiry cannot retract delivered bytes.

## Check Python options before selecting a provider

With uv, setup can download Python and the SDK.

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/workspace-contracts/options.py
```

Seven unsupported settings fail before transport, including the proposed CPU selectors `architecture`, `arch` and `platform`. The Python check only covers this pinned version. Combining a domain allowlist with a network block also fails. The mock checks separate creates for a hostname and an outbound block. Two more creates compare documentation-only IP ranges. Python normalizes `203.0.113.18/24` to `203.0.113.0/24` even with an exact hostname in the other list. Both .18 and .19 are in that range. With only `203.0.113.18/32`, .19 is outside it. The test checks the serialized fields and IP arithmetic without contacting either address. The private SDK transport hook is version-specific. No identity, network route or hosted policy was exercised.

Agent prompt: Compare the data in a Git archive with the files recovered in CI. Identify the observed event and separate app checks from machine guarantees.

The last package revision intentionally tracks both `Rate.py` and `rate.py`. The Linux check archives from the commit, compares each extracted file to its own Git blob and imports both. A stale timestamp-based Python cache returns `42 42` despite matching source blobs of equal size and time. Python 3.12 with `-B` still reads cached bytecode. A fresh `-X pycache_prefix` returns `11 42`. Copying the lowercase file over the uppercase one leaves both paths present but fails the blob check. Preserve both names only when the source tree requires them.
