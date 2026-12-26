# Which state and results survive a job?

Run each section from the repository root. These local checks use synthetic data and no provider credentials. uv may download packages. They measure no hosted performance.

## Can I reuse an unsaved DataFrame after five minutes?

Run the [Jupyter replay](../kernel-replay/) with `WAIT_FIVE_MINUTES=1` to compare a new client on the same kernel with a fresh kernel.

## Which ports and terminal operations does the client request?

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/job-boundaries/client.py
```

A mock transport checks ports 3000 and 8000. The Python 0.7.0 client rejects duplicate, zero, out-of-range and nine-port requests. Four invalid terminal dimensions are rejected before resize. Six local application decisions cover a guest, reader and admin. The client drains an interrupt byte and sends two live resizes to a fake process. It skips a resize after exit and rejects resizing a command without a terminal. No listener, browser or user authentication is involved.

## Does a terminal receive Ctrl+C and does group termination reach every process?

Use Docker with a local Python 3.12 bookworm image and a Linux kernel that supports pidfds (5.3 or later).

```bash
docker run --rm --pull=never --network none --read-only --user 65534:65534 -i python:3.12-bookworm python -IB - < benchmarks/job-boundaries/terminal.py
```

Expect four Linux tests. The bridge holds the PTY master while two successive local socket connections send dimensions. The same foreground PID reports 32 rows by 110 columns, then 40 by 132. The bridge ignores a stale resize, a duplicate sequence and an interrupt from the old connection. The new connection sends Ctrl+C with terminal signals enabled. In a separate test the supervisor handles a group termination signal at timeout, observes its separate-session child's CPU clock advance, and reaps the child. This demonstrates local process semantics only. It does not test a hosted kill path or prove delivery through a browser terminal.

The late cleanup test keeps a Linux process descriptor open across exit and starts a retry. A liveness check on the old descriptor reports that the process is gone while the retry is alive. The test does not force PID reuse. The descriptor belongs to the local supervisor.

The raw-mode test sends ordinary input and Ctrl+C through the current connection. A delayed keystroke and interrupt from the old connection must be refused. The foreground program reads exactly `x` and byte 3. It exits with a different code if it receives SIGINT. Contrast this with the signal-enabled test above.

### Can a child use CPU after the command has exited?

Use a separate Floo Agent Computer for a job whose cleanup must leave a preview untouched. A [command timeout](https://getfloo.com/docs/guides/sandbox-lifetime#does-a-test-timeout-end-the-sandbox) targets the groups in the command's session. Save outputs elsewhere and terminate the job's Agent Computer. A provider that must report CPU used by every descendant needs to expose those measurements separately.

Run the [Linux replay](deadline.py) with a local Docker engine, Linux 5.3+ and the pinned Python 3.12 image already cached. The disposable container runs as an unprivileged user with no network or host mounts. Leave Docker's init option off so Python is PID 1 and reaps the synthetic children. The separate [client test](stream.py) needs uv and can download the pinned package.

```bash
docker run --rm --pull=never --network none --read-only --user 65534:65534 --pids-limit 16 --memory 128m -i python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3 python -IB - < benchmarks/job-boundaries/deadline.py
uv run --no-project --python 3.12 benchmarks/job-boundaries/stream.py Reader.test_command_deadline
```

The replay starts a command with two children and a separate preview control. At its local deadline it signals both known process groups in the command session. After observing the parent's exit it requests two samples from the remaining child in a separate session. That child performs a small calculation between samples. A positive `child_cpu_delta` in nanoseconds measures only that interval. The controller ends that child by process descriptor, reaps it and checks that the preview still answers.

Expect `two command groups stopped, separate child reaped, preview answered`. Missing, mismatched or early samples give no CPU verdict. A flat clock alone cannot show that a process ended. This tests a fixed tree and known identities, not discovery of arbitrary descendants or live enforcement by a provider.

The Python 0.7.0 test expects `scripted command -1 machine before cleanup None machine after cleanup 137`. The sender supplies these outcomes to the real client. The last code comes from this fixture. It neither predicts the exit status of another job nor reports child CPU.

### Can I replay the resize and keys from Chromium?

With Python 3.12, Playwright 1.58.0 and its Chromium installed, run the following from the repository root in Bash. Use a local Docker engine with the same image as above.

```bash
(
  set -e
  frame=$(python3 -IB benchmarks/job-boundaries/keys.py)
  docker run --rm --pull=never --network none --read-only --user 65534:65534 -i python:3.12-bookworm python -IB - --browser "$frame" < benchmarks/job-boundaries/terminal.py
)
```

The offline test page uses 8 by 16 pixel cells and captures a resize to 1056 by 640 pixels. Its key handler maps `x` and Ctrl+C to bytes 120 and 3. Linux receives the recorded frame `[40, 132, 120, 3]` and checks the same three cases. The default run uses those values without Chromium. Neither run exercises a live browser terminal, remote transport or a specific editor.

## What if the log viewer stops reading?

```bash
python3 benchmarks/job-boundaries/logs.py
```

Run on macOS or Linux with Python 3.10+. First a nonblocking write to an undrained local pipe reports that it would block. Draining the pipe restores progress. Pipe capacity here depends on the OS.

A synthetic producer waits for the viewer to checkpoint 65,537 stdout bytes and 73,729 stderr bytes. The viewer closes both files. Two collectors keep draining the pipes to bounded files until the producer exits.

Reopen the saved files using the attempt ID, stream name, byte offset and prefix digest. The first run keeps all 4,194,304 bytes per stream. Each collector stores a digest of the complete stream separately. After log rotation, the same name, length and prefix can hide a changed final byte. Both streams must reject this case, a wrong checkpoint and a missing byte. This example keeps the collectors and their files alive. It cannot recover bytes they never read.

Two more runs cap stderr and stdout in turn at 1,048,593 bytes, partway through a chunk. Once that file fills, its collector keeps reading and hashes the rest. The other file stays complete. The viewer takes no more bytes until the producer exits. Expect this line for the capped stderr run and the equivalent for stdout.

```text
stderr exit 0 seen 4194304 retained 1048593 dropped 3145711
```

The retained prefix must match exactly. The replay refuses a complete download even when the process exits successfully. Use this policy only when losing diagnostics is acceptable. If the whole log is required, reserve enough durable capacity or stop and report incomplete output.

Run the [client check](#does-closing-stdout-stop-a-test) separately. The local collectors sit next to the synthetic producer. A file cap does not bound memory in a remote SDK. Neither test measures hosted progress or compiler speed.

## Can I retain a signed report and fork SQLite safely?

Use Python 3.12 and OpenSSL 3 or later on macOS or Linux.

```bash
python3 benchmarks/job-boundaries/results.py
```

Expect nine tests. A missing or corrupt final file leaves the prior manifest current. The first test has one publisher on a local filesystem. In the concurrent test, three publishers validate immutable sets of 300 files. The controller keeps its pointer in SQLite. One of two replacement callbacks commits. The superseded attempt and a replay cannot advance it. Readers verify all 300 digests in both the old and new sets.

The final checker runs in a separate Python process. It rechecks all 300 files, sums the squares from 0 through 299 to 8,955,050 and prints the expected generation and manifest digest. The failure control exits 7 after printing the same bytes as the passing check. Missing, failed, stale and other-attempt results leave version 7 intact. A matching exit 0 advances it to 8 once. The controller owns the result channel. The files stay immutable during validation and publication.

To isolate the publication checks, run `python3 benchmarks/job-boundaries/results.py Results.test_final_validator Results.test_competing_sets`. No hosted storage or database is involved.

A reader pins the prior version. After publication, the final file in that version disappears. The reader withholds the whole set, including when the file is replaced by the same-length result from the newer version. Restoring the original bytes lets both downloads finish separately. This small test buffers every result before returning any bytes.

The controller signs the report and verifies the saved bytes before the job directory disappears. On simulated day one it rotates signing keys and removes one reader. The remaining reader can still download the old report using the original public key. A missing or wrong verification key, another project, the wrong job and a changed count all fail. Exactly at day 30 the old report expires and the day-one report still works. The app models access. It does not test timed deletion or hosted storage.

A SQLite backup excludes a concurrent uncommitted edit. Independent writes leave the original at 2 and its copy at 3.

For the four SQLite checks alone, run:

```bash
python3 benchmarks/job-boundaries/results.py Results.test_sqlite Results.test_interrupted_backup Results.test_saved_revision Results.test_two_writers
```

The second backup stops after one page as a writer commits revision 2. A retained read transaction still sees revision 1. The controller discards the partial copy, starts a new backup, checks integrity and revision, then renames the closed file to a fresh path. A new connection refuses to substitute revision 2 for 1. This uses one publisher on one local filesystem. It does not recover a lost database connection.

The third test closes the original connections and restores a saved backup into a fresh directory. A different database with the same revision passes SQLite integrity checks but fails the controller's digest check. The saved file stays at revision 1, the source advances to 2 and the branch reaches 3. A repeated restore refuses to overwrite that branch. The example reads a tiny backup into memory.

The fourth test starts two [deferred transactions](https://www.sqlite.org/lang_transaction.html). Only the first reads before the writer commits. During a page-by-page [online backup](https://www.sqlite.org/backup.html) the source changes two tables together. The pinned reader sees revision 1, blue. The late reader sees 2, gold and refuses to publish it as 1. Both agents restore the verified file in separate directories. They hold write transactions at the same time and commit 3, green and 4, red. The saved digest stays unchanged. This tests SQLite on local files.

## Can I fetch only one failed case from a batch?

Use uv. Setup can download Python and the pinned Floo SDK.

```bash
uv run --no-project --python 3.12 benchmarks/job-boundaries/inspect_case.py
```

Expect three tests. The app already has a trusted index of 300 small files. For case 271, the [Python client check](inspect_case.py) opens the recorded session and requests one file. It rejects a stale attempt and an arbitrary path before contacting the transport. A same-length edit from FAIL to PASS and a short reply both fail verification. The fake transport records SDK operations only. Measure VM attachment on your deployment separately.

Agent prompt: Retrieve case 271 using the trusted index. Show which requests the client made and why the changed result must be withheld.

## Can a Rust cache reuse work without mixing owners?

Use Python 3.10 or later and a locally installed Rust toolchain with Cargo.

```bash
python3 benchmarks/job-boundaries/cargo.py
```

Two local threads compete for one project A key. SQLite admits one writer. A competing attempt cannot release the claim. The controller keys a private [Cargo build directory](https://doc.rust-lang.org/cargo/reference/build-cache.html) by project, lockfile digest, compiler identity, target, profile, features and ordered [compiler flags](https://doc.rust-lang.org/cargo/reference/environment-variables.html). A changed lock, another project, another target, a simulated older compiler identity, different features and new flags all reject the original key.

Six frozen native builds print 42, 42, 42, 43, 42, 42. Cargo reports fresh on the second and fifth. The fourth changes features. The sixth uses `-Copt-level=1`. The controller saves a separate digest of the target paths, modes and bytes after each successful build. Changing project B’s file leaves A intact. A same-length change in A’s dependency file blocks reuse before Cargo runs. Keep a failed writer’s claim until inspection.

This trusted local example stores the digests in memory for one invocation and uses separate writable directories. In a service, keep trusted records outside the build and enforce project access before mounting anything. A digest cannot isolate writers. The [Floo volume guide](https://getfloo.com/docs/guides/sandbox-files#can-two-rust-builds-reuse-a-cache-safely) covers commit timing.

Check Python SDK 0.7.0 locally with uv. The read-only volume handle rejects both batch upload and removal with networking disabled. Hosted mount permissions are outside this check.

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/job-boundaries/cargo.py --check-sdk
```

To check a second target, append `--check-target aarch64-unknown-linux-musl` only if that target is installed and differs from your host. The two offline `cargo check` calls report fresh false then true without linking or running a binary for that target.

## Can an urgent fix go first and can I inject a delayed reply?

On macOS or Linux with Python 3.12 or later:

```bash
python3 benchmarks/job-boundaries/schedule.py
```

Six tests cover an application queue and a local datagram socket pair. With both slots busy, an urgent fix waits for a release, then starts before 500 queued jobs.

Run `python3 benchmarks/job-boundaries/schedule.py Jobs.test_headroom` to test the reservation separately. With one vCPU free the two-vCPU fix stays queued. In a four-vCPU budget, hold two for the fix before admitting nightly jobs. The controller keeps two one-vCPU jobs running, runs the fix ahead of 500 pending jobs and verifies it returns 42. Both original processes then finish under their original PIDs. Nightly job 0 goes next. The processes are real local Python programs. The CPU budget is simulated. Reserving quota in the app does not reserve a physical machine.

Under 20 consecutive slot releases with a new fix at each release, strict priority starts 20 fixes and zero nightly jobs. A limit of three consecutive fixes starts 15 fixes and five nightly jobs, in order within each queue. Slot 2 stays occupied throughout. This limit applies when a nightly job can use unreserved capacity. A nightly turn cannot consume the two reserved vCPUs. These are admission counts from a local policy. There is no provider scheduling or latency measurement.

After three fixes a dispatcher process exits. Two SQLite connections compete to reserve the next job for the same completion. Exactly one reserves the first nightly job. Repeating the completion or naming the other slot changes nothing. Fix four gets the following opening. This tests a database reservation only. A lost response from a provider still requires reconciliation before another launch.

Separately, two processes exchange five numbered messages. The responder waits at least 300 ms for each reply it sends and skips replies 2 and 4. It does not modify a network interface or measure packet loss.

Agent prompt: Explain which state the controller must preserve, what a fresh process can read and which assertions need a real hosted run.

## Can I replay a mobile sync failure without booting a device?

From the repository root on macOS or Linux with Python 3.12 and uv:

```bash
python3 benchmarks/job-boundaries/schedule.py Jobs.test_delay
python3 benchmarks/job-boundaries/mobile_sync.py
uv run --no-project --python 3.12 benchmarks/job-boundaries/mobile_client.py
```

Expect eight tests in three programs. In the first, the responder skips two replies. To test loss after transmission, run `python3 benchmarks/job-boundaries/mobile_sync.py Sync.test_udp_relay`. The client, relay and echo server run in separate processes on IPv4 loopback. The relay receives all five UDP replies in both runs.

| Relay policy | Client receives | Added delay on the reply path |
|---|---|---|
| Forward all | 1, 2, 3, 4, 5 | None |
| Drop 2 and 4 | 1, 3, 5 | At least 300 ms per forwarded reply |

The test checks the reply IDs, minimum elapsed time and empty receive queue. The relay only affects messages sent through it. Host settings stay unchanged. Use a network emulator to test packet loss below the socket layer.

The [sync responder](mobile_sync.py) applies +7 and holds the reply beyond the client's 300 ms timeout. A retry with the same edit ID returns 7 without repeating the write. The next edit adds 4. A late 7 cannot replace 11. Reusing the first ID for +99 fails. A second test refuses the wrong operation or attempt while a request is pending.

The restart check stores the edit and attempt in SQLite before sending. The first client times out and exits. A fresh client retries. The responder deliberately delivers the old reply first. The edit stays pending until the reply to attempt two arrives. The total is 7 after one write. Reopening the completed outbox sends nothing.

Run `python3 benchmarks/job-boundaries/mobile_sync.py Sync.test_responder_restart` for the other side of the exchange. The responder commits +7 and its receipt in one SQLite transaction, exits with code 17 and sends no reply. A new process opens the same database. The retry returns the saved 7. After +4, another replay still returns 7 and the total stays 11. Changing +7 to +99 fails. A second synthetic account can reuse the ID independently and finishes at 2. The test checks three receipts. In an app, derive the account from the authenticated caller and retain receipts through the retry window. This covers writes in one database. External actions need their own duplicate protection.

The [Python client](mobile_client.py) requests blocked networking, stages the same program and asks for termination after either exit status or a failed file write. The transport is simulated. No device or hosted execution is involved.

Agent prompt: Explain why an edit ID survives a retry while the request attempt changes. Identify the two writes that should count.

## Did the Android test run at all?

```bash
python3 benchmarks/job-boundaries/android_result.py
```

Expect seven [synthetic checks](android_result.py). A trusted runner records the run ID, emulator serial, acceleration check, boot state, install result, command exit, one JUnit test and a run-specific completion marker. An unavailable device or failed install cannot count as an assertion failure. Stale captures, missing results, wrong tests and skips cannot pass. The runner assigns a fresh launch ID on restart, checks it before and after the test and adds that ID to the result envelope and log marker. These fields are synthetic. Reusing the same serial and run ID with an earlier boot's XML or log fails the check. The fresh pair passes. It never starts Android or tests acceleration.

For a retry on the same boot, use a new run ID. The old completion marker alone fails. The mock [logcat](https://developer.android.com/tools/logcat) check expects a serial, raw formatting and the `SyncCheck:I` filter. It saves the bytes to a new file even when capture fails or times out. A marker from either failed capture cannot pass. The test rejects overwriting an earlier log. In a real run, arrange for the test harness to emit the marker under your chosen tag and collect the log before teardown.

Agent prompt: Which evidence distinguishes an installation failure from an assertion failure? Identify a stale log that must never be used to pass a test.

## Can Node stop a test and keep a preview open?

From the repository root with Bash, npm and Node 22.19 or newer, run the 13 local checks.

```bash
bash benchmarks/job-boundaries/stop.sh
```

Setup installs `floo-sandbox@0.9.2` in a temporary directory. The fixture replaces fetch before creating the client. It supplies scripted replies for two commands on one Agent Computer.

In the first three checks the reader sees `ready`. Calling `await run.kill()` targets the test only. The preview returns 0 in every case. The test outcome comes from `await run.wait()`.

| Reply | Test outcome |
|---|---|
| Signal 9 | 137 |
| The stop request reports a missing command and the original output records success | 0 |
| The output reply cannot supply an exit status | `NotFoundError` |

Keep the command handle in the trusted controller. These tests verify client requests and exit handling only. They cannot measure hosted cancellation time, check descendant cleanup or verify a live preview.

### What if the app restarts without the command handle?

The other ten checks start with a fresh client and a trusted app record. A matching receipt from the grader binds the owner, machine, attempt, revision, command exit and digest. For an active workspace the client reads `/work/trial-7.txt` and verifies the bytes. A machine exit of zero still needs an archive. An accepted external copy works with no workspace requests.

Changing 42 to 43 leaves the byte count unchanged and fails verification. A missing receipt stays pending. The code issues no run, kill or terminate request on recovery. The synthetic records stand in for durable app state. Authenticate the caller and load the current record server-side.

## Does closing stdout stop a test?

```bash
uv run --no-project --python 3.12 benchmarks/job-boundaries/stream.py
```

The [Python 0.7.0 client check](stream.py) uses a scripted transport. Expect twelve tests to pass.

- A [command deadline](#can-a-child-use-cpu-after-the-command-has-exited) leaves the scripted Agent Computer running until the caller terminates it.
- With `text=False`, the SDK receives 64 chunks of 65,536 bytes on each stream before either reader starts. Both digests match after `wait()`. To run only this check, append `Reader.test_unread_pipes` to the command. The sender is simulated. The client uses the published package.
- After the first line, a slow viewer leaves another 1,310,720 bytes readable in the client.
- Closing stdout leaves the command running. The controller rejects a stale ID and requests termination while another reader waits. A second stop checks the same ID after a lost reply. This serialized example sends one termination request.
- An unconfirmed stop stays unresolved. Persist the stop request before sending it. A crash between recording and sending needs investigation.
- A fresh controller checks the pending ID without repeating the stop. A late machine exit of 0 and a command exit of 137 are independent scripted replies. Only the command result can settle this test.
- A broken output stream leaves the command outcome unknown. Reopening the Agent Computer checks its state. The fixture never starts a replacement command.
- Cancelling a pending async line read leaves the command running. A second read on the same handle gets `answer: 42` without a final newline. Two orders of Stop and result delivery give opposite app decisions even though the command exits 0 both times. The first conditional database update wins.
- Three checks stage one saved file in a disposable test workspace. An edit after the copy survives cleanup in the original. An edit before the copy fails the approved digest check. Selecting the editor as the test destination fails before any SDK request.

The controller owns the entire disposable Agent Computer. A real app must authorize the attempt, keep the ID durable and coordinate concurrent stop requests. This test measures no cancellation delay.

## Can one image run Python, Node.js and R?

Use Bash and a local Linux Docker engine. The build downloads the pinned Node base and Debian packages. Review the [Dockerfile](snippets.Dockerfile) and [fixed programs](snippets.py) before running them.

```bash
bash benchmarks/job-boundaries/snippets.sh
```

Each interpreter adds the same three integers from stdin in a fresh working directory. Require three totals of `42` and a zero exit status. Reject a wrong total and a correct total with exit 7. The check runs in one network-disabled container with a read-only root and a writable temporary directory. It leaves the local image in Docker's cache. The ten-second limit applies to each subprocess. No hosted startup, security or response-time guarantee follows from this test.

Agent prompt: Explain when a viewer may reconnect, who owns the stop request and which parts of a ten-second response budget the local image check excludes.

The script prints the architecture, exact installed interpreter versions and local image ID. To repeat without a build, pass `--local-image` and the full `sha256:` ID of your trusted build to the same script. The second pass pins one input in memory. Editing the source after Python runs leaves Node and R on the approved bytes. Reading the changed file separately gives 43. A fresh directory alone cannot isolate untrusted users.

The last check drops the Python completion receipt after writing `42`. The caller retries the pure calculation in Node.js in a new directory. The caller checks the attempt, interpreter, version, command, input digest and output digest. It rejects the previous file even though both contain `42`. The in-memory receipts stand in for trusted app records. Reconcile any external writes before repeating a job with side effects.

## Do ten-second commands give a ten-second answer?

From the repository root with curl and Python 3.12, read the archived data only.

```bash
(
  set -e
  data=$(mktemp)
  trap 'rm -f "$data"' EXIT
  curl -fsSL https://raw.githubusercontent.com/perceptron-papers/code-floo-sandbox-cold-start-measured-50-times/805242ecc927f38fcbcb802f2b7113f8ff2a693b/results.json -o "$data"
  python3 benchmarks/job-boundaries/ten_seconds.py "$data"
)
```

Five checks verify the pinned archive digest, 50 distinct first results, missing and duplicate rows, changed output and a separate warm-time calculation. The [original driver](https://github.com/perceptron-papers/code-floo-sandbox-cold-start-measured-50-times/blob/805242ecc927f38fcbcb802f2b7113f8ff2a693b/cold_start.py) saved three repeat durations per machine without the outputs. Count only the 50 first commands for correctness. The archive comes from Perceptron Papers, a Floo affiliate.

Expect 50/50 Python command calls under ten seconds and 49/50 sums of creation time and first command time under ten seconds. This measures neither Node nor R. The model uses [published rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing) and three two-second snippets at 1 vCPU with 512 MiB. Two four-second waits at the 0.25 vCPU floor bring assumed VM usage to 0.00012917 credits. A real invoice also depends on setup, teardown, worker activity, storage and plan terms.
