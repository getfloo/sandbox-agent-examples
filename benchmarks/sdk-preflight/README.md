# Is the sandbox SDK too old or is one method missing?

Check the client before creating an Agent Computer. This local replay shows two different failures with the published `floo-sandbox` packages. Each recovered client saves a tiny program, reads it back and checks the bytes before running it locally. Expect `42` and exit code zero.

## Run

Use Bash, uv and Node 22.19 or later with npm. From the repository root run both checks or pass `python` or `node` to select one.

```bash
bash benchmarks/sdk-preflight/run.sh
```

Setup downloads any missing packages and Python 3.12. The script uses temporary directories, a wheel hash list and an npm lockfile. It leaves the project's installed versions alone. The checks use in-memory file transports and local interpreters. They need no credentials and send no requests to Floo.

[Replay the Modal migration](modal-migration/) with two file revisions and check how a local requirements file affects the image.

## Does my first command clean up after a failure?

Run the [first command](https://getfloo.com/docs/guides/sandboxes#create-a-sandbox) locally with the same tools. Only the wrapper substitutes a test transport. Running the snippets on their own with a real key uses hosted compute.

```bash
bash benchmarks/sdk-preflight/first.sh
```

The wrapper checks the same snippets with three isolated Python and Node SDK pairs. It starts with Python 0.5.5 and Node 0.7.15, then 0.6.0 and 0.8.0, then [Python 0.7.0](https://pypi.org/project/floo-sandbox/0.7.0/) and [Node 0.9.2](https://www.npmjs.com/package/floo-sandbox/v/0.9.2). For each pair, expect nine Python first-command cases, three Python counter tests, eight Node first-command checks and one resize check per language. The final line is `Node resize requests OK`.

All three pairs send requests for 2048 MiB, 512 MiB and zero warm seconds through a test transport. The test verifies the requested settings. See the [resize replay](../intermittent-edit/repair-cost/#how-many-seconds-was-the-vm-attached-after-a-resize) for why a new target can differ from the memory held by the running VM.

The snippets require `FLOO_SANDBOX_APP` because app names are unique across Floo. Choose an app in your org or an unused name for a new app. Both clients stop before sending a request if the name is empty. The replay supplies a different synthetic app name for each remaining case.

The clients send a synthetic org ID, request a 600-second lifetime, write the file, then request 30 seconds for its command. Both checks run the fixed file locally. The harness supplies synthetic replies, including the timeout.

| Reply | What the caller accepts |
|---|---|
| Exit 0 and output 42 | Print 42 after termination succeeds. |
| Wrong output, exit 7 despite printing 42, command timeout (exit -1), or failed write | Attempt termination once and report failure. |
| Termination failed | Report failure even if the program passed. Closing the Node client only releases connections. |
| Create failed before returning a handle | No termination request. Node still closes the client. |
| Python received an ID but lost the session response before returning the handle | The caller cannot terminate by handle. Check the org’s [running Agent Computers](https://getfloo.com/docs/cli/sandboxes#list) before retrying. |

These cases check client behavior. They do not verify remote deletion, plan capacity or charges. Ask your agent to identify which failures need reconciliation before a retry.

## Did the second command read the first command’s file?

The same `first.sh` run checks the [timing example](timing.py.txt). The SDK writes an initial zero before either command needs the directory. Two real Python processes then increment that file in one temporary workspace. The local test substitutes the SDK transport and skips the 20-second sleep. It rejects a second process that sees the initial zero again and a process that prints the right answer but exits 7. All three cases check the termination request. These checks cannot establish VM attachment, elapsed time or remote cleanup.

## Diagnose the failure

| Case | Expected result | Next action |
|---|---|---|
| Python 0.2.0 request version passed to the compatibility check from 0.5.5 | `InvalidError` containing `too old for this server` | Check what pinned the client before upgrading. |
| Python 0.5.3 or Node 0.7.10 | The filesystem round trip passes. Calling `sb.open` raises `AttributeError` or `TypeError`. | Use `sb.filesystem` to write a whole file or upgrade for file handles. |
| Python 0.5.5 or Node 0.7.15 | Append succeeds, the original program is intact and the local result is 42. | Return to the [first command](https://getfloo.com/docs/guides/sandboxes#create-a-sandbox) in a compatible environment. |

The Python run executes two tests per client for 0.5.3 and 0.5.5. Expected errors count as passes only when the check sees the specified failure. The Node run checks both releases with strict assertions. The replay uses version-specific SDK internals to stand in for the service. It cannot tell you what a live endpoint accepts, how long a VM takes to start or what a command costs.

## Check your project

Run these in the same environment as the failing program. Use the Python interpreter that starts the app.

```bash
python3 -c 'import sys, floo_sandbox as f; from importlib.metadata import version; print(sys.executable, version("floo-sandbox"), f.__file__, hasattr(f.Sandbox, "open"))'
python3 -m pip check
```

```bash
node --version
npm ls floo-sandbox
node --input-type=module -e 'import { Sandbox } from "floo-sandbox"; console.log(typeof Sandbox.prototype.open)'
```

For a direct install, test an upgrade in a clean project first. Check the [SDK upgrade guide](https://getfloo.com/docs/guides/sandbox-options#upgrade-the-sdk) and [Modal file compatibility](https://getfloo.com/docs/migrate/from-modal#files-opened-with-sb-open). If a framework adapter requires an older SDK, preserve its dependency constraints. Use a separate environment for standalone commands.

Agent prompt: Reproduce the two errors. Explain why a successful file write can coexist with a missing file handle. Identify the pin that needs to change before trying a hosted job.

## Can I test a finished build on a smaller Agent Computer?

Use a filesystem snapshot when the test needs the finished files and can start in a fresh process. Stop the build and its background processes first. Keep the source until the copy passes your check. A memory snapshot serves a different job and requires the default size.

Run from the repository root with Bash, uv and Node 22.19 or later with npm.

```bash
bash benchmarks/sdk-preflight/image.sh
```

Setup downloads Python SDK 0.6.0 and Node SDK 0.8.0. No credentials are needed. [Python](test_image.py) and [Node](test-image.mjs) each run four checks. Expect Python `Ran 4 tests` and `OK`, then four Node lines ending in `OK`.

The SDKs request a filesystem image with a one-hour maximum lifetime. They use its returned ID for a separate 1-vCPU, 512-MiB Agent Computer with a five-minute timeout. The test checks a synthetic revision at `/work/build.txt`.

| Simulated reply | Expected action |
|---|---|
| Source still busy | Stop before requesting a copy. |
| No room for the copy | Surface the create error. No handle returned in this case. |
| Copy says revision-6 | Reject it and terminate the copy. |
| Copy says revision-7 | Accept the marker and terminate the copy. |

The caller owns the source throughout. In a real build, write the marker after success and verify the artifacts your test consumes. A missing create response needs reconciliation before retrying. An explicit capacity refusal is a different case.

This checks request construction, revision selection and cleanup against synthetic replies. It does not copy a hosted disk, prove that a build fits in 512 MiB or measure a bill. [Compare file and memory snapshots](https://getfloo.com/docs/guides/sandbox-options#memory-snapshots).

Agent prompt: Run the offline image check. Show which ID was used to create the copy, which handle was terminated and how a stale build was rejected. Do not start a hosted job.

## What if the saved build image is gone?

Pin the filesystem image ID and the expected artifact independently. Keep the source Agent Computer ID, revision and SHA-256 of the finished bytes in a trusted record outside the workspace. This example checks one JSON result. For a full build, verify every required file against a trusted manifest.

From the repository root, use Bash and Node 22.19 or later with npm.

```bash
bash benchmarks/sdk-preflight/recover.sh
```

The script installs locked Node SDK 0.8.0. [The replay](test-recovery.mjs) replaces HTTP with synthetic replies. No account or API key is needed. Expect 16 checks, four `ACCEPT` and twelve `STOP`. Each stop is an expected failure. The last line shows a separate compute model.

| What happens | What the replay proves |
|---|---|
| Wrong image requested | The controller rejects it before sending a request. |
| Missing image or expiry during a capacity wait | No default image, rebuild or new snapshot is requested. |
| Either of two temporary host capacity replies | One SDK create call makes two requests with the same image ID when the second succeeds. The file capacity case stops after one request. |
| Missing workspace, changed bytes, different expected revision or unconfirmed cleanup | No accepted result. The controller attempts termination only on the returned test copy. |
| Explicit replacement, after the failed attempt has stopped | The source must be available and match. Save the new image ID with its predecessor before creating the copy. Read the artifact back from that copy. A changed source, a failed save or a change between read and snapshot stops the run. |

The ledger is in memory for this replay. Persist it in the application before using a replacement in a real job. If the source is gone, stop and ask for a separately approved rebuild from retained inputs. A lost create reply needs [reconciliation](https://getfloo.com/docs/guides/troubleshooting#what-if-i-lost-the-reply-when-creating-an-agent-computer) first.

At the [published compute rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing), assume a 512 MiB test uses one full vCPU for six seconds and stays warm at 0.25 vCPU for another 12 seconds. That costs 0.00015 credits. Repeating a 60-second build at two full vCPUs and 2 GiB adds 0.00200 credits. These are assumed billed intervals for one successful test. The model excludes initial preparation common to both paths, failed attempts, snapshot and file operations, storage, orchestration, plan fees and inference. The replay measures no hosted time or bill.

Agent prompt: Run the replay. Explain why a temporary refusal yields two creates on one image, expiry ends the attempt and an explicit replacement needs two artifact reads. Do not start a hosted job.

## Can two agents replace the same expired build image?

Let one worker refresh the cache while the others wait for the result. If two workers already started, the application can accept one replacement and keep both attempt receipts. This replay uses SQLite and temporary files. It needs Python 3.10 or later and no credentials, packages or network.

Run these commands from the repository root.

```bash
cd benchmarks/sdk-preflight
python3 cache_race.py
python3 -m unittest test_cache_race
```

[The replay](cache_race.py) starts two threads with separate connections. Both see generation 7. It lets B commit first so A arrives late. Expect `winner=im-b generation=8` followed by the SHA-256 of the accepted bytes. [The 16 tests](test_cache_race.py) also force A to finish first and run an unrestricted race.

- Save a trusted attempt ID, cache key, previous generation and image ID, required revision and digest. Give each attempt a distinct image and disposable test copy.
- Compare the copy with the expected digest. Update the cache only if the entire previous record still matches. Increment the generation and record the outcome in the same transaction. A failed receipt write rolls back the selection.
- If the commit reply is lost, read both the attempt receipt and the current selection. An earlier winner can already have a successor. Stop on an unresolved outcome. Verify the selected revision and bytes again before accepting them.
- Resolve ownership from the authenticated caller in your app. The replay passes a synthetic owner to model this check. Cleanup removes only that attempt's scratch file. In Floo, end the disposable Agent Computer by its own ID. The filesystem image has a separate lifetime.

The [previous SDK replay](#what-if-the-saved-build-image-is-gone) checks a missing image and an explicit replacement. This example models the database decision. Floo does not run this application protocol for you.

At [published rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing) one rebuild and verification cost 0.00215 compute credits, one rebuild with two checks costs 0.00230 and two rebuilds with two checks cost 0.00430. Each row accepts one replacement. Each rebuild uses 2 full vCPUs and 2 GiB for 60 seconds. Each check uses 512 MiB with 1 full vCPU for 6 seconds and 0.25 vCPU for 12 warm seconds. These are assumed billed intervals. Price waiting workers, extra attempts, database, storage, file operations, inference and plan fees separately. No provider performance or cost was measured.

Agent prompt: Run both commands. Trace the lost reply across two generations and show which scratch file the late worker can remove. Explain why preventing a duplicate publication cannot refund a duplicate build.

## How do 12 agents share one build?

Use one coordinator for jobs that can reuse the same approved files. Key the build by org, revision, input digest, dependency lock, runtime and expected artifact digest. Give each caller a separate test workspace when it needs to write.

Run from the repository root with Python 3.10 or later. This SQLite replay needs no packages, credentials or network.

```bash
cd benchmarks/sdk-preflight
python3 single_build.py
python3 -m unittest test_single_build
```

[The replay](single_build.py) races 12 threads on separate connections. It also runs 12 independent builds with the same inputs for comparison. [The 19 checks](test_single_build.py) include a byte comparison between the shared and separate outputs.

```text
callers=12 builds=1 snapshots=1 verified=12
separate callers=12 builds=12 snapshots=12 verified=12
lost_reply=unresolved extra_starts=0 cleanup=held
modeled_credits shared=0.00380 separate=0.02580
```

| Last durable state | What another worker can do |
|---|---|
| Reserved, lease expired | Take the second and final lease. The old epoch cannot start work. |
| Start recorded, build outcome unknown | Wait for a verified completion. A crash just before sending can leave work blocked. |
| Verified workspace, lease expired | Recheck the bytes and finish the snapshot step without rebuilding. Only the original creator may clean up that workspace. |
| Snapshot requested, ID missing | Stop. A timeout cannot tell whether the image exists. Accept only a trusted reply tied to the original request. |
| Image ID committed, reply to caller lost | Read the saved ID and verify the bytes. A missing or changed image blocks use. |

The controller supplies synthetic time. Each lease lasts ten ticks. Each waiter reads at most three times with one- and two-second pauses between reads. These are example choices. The coordinator records intent before each external action. If it cannot reconcile an outcome, it holds cleanup and sends no replacement. The test simulates trusted receipts with local objects. Authenticate callbacks and keep the records in a shared database in an app. An unresolved attempt needs investigation before new work is authorized.

The local counts refer to file operations and builds of a fixed synthetic result. No hosted VM was launched. The separate [compute model](#can-two-agents-replace-the-same-expired-build-image) assumes one 60-second build or twelve, each at 2 full vCPUs and 2 GiB. Both paths include 12 checks at 512 MiB, 6 seconds at one full vCPU plus 12 warm seconds at 0.25 vCPU per check. The model omits queue orchestration, storage, other attempts, database, model calls and plan fees. It measures neither speed nor a bill.

Agent prompt: Run the matched control. Identify which phase allows takeover, why losing the image ID blocks another snapshot and which worker can end the original workspace. Keep the run local.

## Can I rerun the exact approved dependencies?

For compiled packages, [check the native wheel against the target before creating a workspace](native/).

Save the base image digest and package hashes with the approved revision. A tag and a version can stay the same while the program changes.

Run from the repository root with Bash, uv, Node 22.19+ and npm. Setup downloads Python 3.12 if needed and installs the pinned clients. The tests use synthetic files and local replies without credentials.

```bash
bash benchmarks/sdk-preflight/inputs.sh
```

Expect 13 passing tests and these lines.

```text
Python 0.6.0 and Node 0.8.0: tag text unchanged, pinned references differ
approved=2 control=1 mismatches_blocked_before_dispatch=7
modeled_credits_per_pass once=0.00050 after_retry=0.00100
```

- [Python](test_inputs.py) and [Node](test-inputs.mjs) capture the create requests from `Image.from_registry(ref)` and `client.images.fromRegistry(ref)`. Each sends `FROM` with the supplied reference. Editing a local lockfile leaves that recipe unchanged. Changing the digest in the reference changes the recipe.
- The app compares the revision, target platform, base digest and hashes of the script, lockfile and wheel with an approved record. It hands the verified bytes directly to the next step. Even an updated wheel with a matching new lock needs approval. A retry repeats the check.
- Two local wheels named `fixture_rule-1.0-py3-none-any.whl` disagree on whether 80 passes. The approved rule accepts two of 79, 80 and 81. A separate control accepts one. With the original lock, `uv pip install --require-hashes` rejects the changed wheel before installation.

The digests for the base images stand in for trusted registry metadata. This test uses a fixed one-line recipe. Include the whole recipe and any other build inputs in a real approval. The replay never resolves a registry tag, pulls an image or starts a hosted machine.

The [VM rate model](https://getfloo.com/docs/guides/sandbox-sizes) assumes 512 MiB throughout, 30 seconds at one full vCPU and 12 warm seconds at 0.25 vCPU. One correct run costs `(30 × 0.0525 + 12 × 0.01875) / 3600 = 0.00050` compute credits in the model. An equally billed wrong run followed by one correct run doubles that figure. Divide by accepted runs, never by individual test cases. With zero accepted runs the ratio is undefined. This excludes preflight, image builds, worker, files, storage, database, model calls and plan fees.

Agent prompt: Run the replay locally. Which change leaves the SDK recipe unchanged but changes the score? Show where the app rejects it and where the installer independently checks the hash.

## Can a second Python client finish a repair?

From the repository root with [uv](https://docs.astral.sh/uv/), run the two scripts in separate environments. Each script declares its own package versions. Setup downloads Python and packages as needed. Neither script needs a key.

```bash
uv run --no-project --python 3.12 benchmarks/sdk-preflight/harness.py
```

Expect `exit 1 -> reconnect -> exit 0, total 12`. The [harness](harness.py) uses `floo-sandbox==0.7.0` with synthetic replies. A fresh Python interpreter reads the saved ID, reopens the original workspace and changes subtraction to addition. The mock stores the file in a temporary directory. The original process verifies the saved bytes and owns cleanup. A local Python process runs each test. A changed file or finished workspace stops the edit. The read and write are separate calls. Coordinate concurrent writers in the app.

Three additional cases interrupt the write reply. The client reopens the same ID and reads the file once. Only an exact match for the proposed repair proceeds to the test. The old source or a conflicting edit stops the run. Each case sends one repair write. This handles an ambiguous file update. A lost command result requires its own completion record.

## Which AgentEnv provider resets the task?

```bash
uv run --no-project --python 3.12 benchmarks/sdk-preflight/episodes.py
```

The [routing check](episodes.py) loads `agentenv-floo==0.0.1` with its required `floo-sandbox==0.2.0` for local inspection only. Expect `FlooProvider` to reject a mismatched agent image digest and an in-place reset. AgentEnv's `LocalSandboxProvider` requests a replacement task container from the pinned image. The mock VM records the commands without executing them.

For the separate reset test, use a local Linux Docker engine on macOS or Linux with the pinned Python image already present.

```bash
ref=python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3
docker image inspect "$ref" >/dev/null
uv run --no-project --python 3.12 benchmarks/sdk-preflight/episodes.py --containers
```

Expect one offline install and exits 31 then 0. A setup container installs a synthetic wheel once. Two fresh task containers mount those dependencies read-only, check the module digest, compute 42 and create the same answer path exclusively. The first exits with a deliberate error after writing. The second would fail if that answer survived. All three containers run with networking disabled. This checks local Docker behavior only. It does not run a deployed AgentEnv service or a hosted Agent Computer.

Agent prompt: Run both local checks. Identify the ID that should survive a repair, which state must be fresh for each episode and which process owns cleanup.


## Can I try the cart test before I create an app?

Run the [Agent Computers page](https://getfloo.com/sandboxes) example with the Python SDK and a local transport. Setup may download the pinned Python package.

```bash
uv run --no-project --python 3.12 benchmarks/sdk-preflight/cart.py
```

Expect three tests. Existing and new app names exercise different lookup requests. Both files are written to a temporary directory and Python runs the cart test there. Changing the total to zero produces an assertion failure. All three paths request termination. The transport returns synthetic IDs. No app is created and no hosted VM state or billing is measured.
