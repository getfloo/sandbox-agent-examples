# Can I move an E2B file edit and test loop to Floo?

Use the same failing test on both clients. Require the same patch to pass again in a clean directory. The [adapters](../adapters.py) borrow their workspace. Only the caller that owns a disposable workspace ends it.

Run from the repository root with Bash, Git and uv.

```bash
bash benchmarks/intermittent-edit/sdk-check/check.sh
```

Setup downloads Python 3.12 if needed and installs [hash-pinned packages](requirements.txt) in a temporary environment. The [test](check.py) uses [E2B 2.68.1](https://pypi.org/project/e2b/2.68.1/) and [Floo 0.7.0](https://pypi.org/project/floo-sandbox/0.7.0/) with local transport replies. It needs no keys. Do not pass real sandbox handles to the test.

Expect 15 passing tests and these lines.

```text
floo-sandbox 0.7.0 and e2b 2.68.1
local commands: 1, 1, 0 | clean reapplication: 3 cases passed
sha256 3dcd0003b568c164aa9cd4aa5d031142a25937c0c684e64da13e25ee0734e1dd
verified ZIP after local cleanup: 303 bytes 91d9cec99f54f5abc7b886776e84eb7af3f76c91d76a24031ee1115ba1b582ef
mock deadlines: Floo -1 | E2B TimeoutException | owner cleanup requested
```

## What changes in the Python loop?

| Operation | E2B | Floo |
|---|---|---|
| Write text | `box.files.write(path, text)` | `box.filesystem.write_text(text, path)` |
| Read text | `box.files.read(path)` | `box.filesystem.read_text(path)` |
| Read a small ZIP | `bytes(box.files.read(path, format="bytes"))` | `box.filesystem.read_bytes(path)` |
| Launch the test | `box.commands.run("python3 -B check.py", cwd="/work", timeout=30)` | `box.exec("python3", "-B", "check.py", workdir="/work", timeout=30)` |
| Command exits 1 | Catch `CommandExitException` and retain `exit_code`, `stdout` and `stderr` | Read the streams and check `process.wait()` |
| Time runs out | The stream deadline raises `TimeoutException` | A reply marked timed out returns `-1` from `wait()` |
| End the owned test copy | Check the boolean from `box.kill()`. A missing ID returns `False`. | Use `box.terminate(wait=True)`. Preserve the ID if the reply is lost. |

Both command settings are 30 seconds. On E2B the client passes 30,000 milliseconds to the command stream. On Floo it sends 30 seconds in the run request. A stream timeout leaves the process outcome unknown. Check the job receipt and workspace before retrying. A missing Floo return code raises `NotFoundError` in this case. Keep command failures, transport errors and cleanup outcomes separate.

## Can I keep a build artifact after cleanup?

Copy the file out **before** the owner ends the sandbox. Both Python clients can do this. E2B returns a `bytearray` in bytes mode. The [adapters](../adapters.py) return immutable bytes for both clients.

[save_result](artifact.py) borrows the workspace. Pass a destination in a directory the caller owns, outside the sandbox, with one writer. For a small file that fits in memory, check length and SHA-256 against a trusted build manifest. Write a temporary copy beside the destination, read it back and replace the destination only after the bytes match. The helper leaves cleanup to the caller.

The local test packages the corrected source and test output as a reproducible ZIP. It checks a pinned digest, removes the temporary workspace and opens the saved copy to verify both entries.

| Failure | What to do |
|---|---|
| Command failed or output is missing | Check the command receipt. Never report a previous copy as this run's result. |
| Short download, same-length corruption or failed local readback | Preserve the previous copy. Retry the transfer against the same manifest while the owner still has the file. |
| Valid copy but no cleanup confirmation | Keep the verified file. Reconcile the original sandbox ID before starting another job. |

A digest checks byte identity. A digest supplied only by the same untrusted job cannot establish that its output is correct. The fixture checks the patch independently on a clean copy.

## What did the replay prove?

The test maps both workspace roots to `/work` and uses separate temporary directories. Supply a writable path for each real workspace. The E2B adapter defaults to `/home/user`. The Floo adapter defaults to `/work`.

The [original fixture](../replay.py) fails at 5,000 cents and the first edit fails at 4,999. At virtual second 40 the caller reads the saved edit and corrects it. At second 60 it retries. The test compares every file operation, the expected diff and the unchanged test file. It then reapplies each patch with Git on a pristine copy. A stale final write fails verification.

The local harness supplies E2B file HTTP replies and process events, Floo transport responses, synthetic deadlines and cleanup receipts. Python, Git and ZIP handling run locally. The clock skips the wait. Neither SDK connects to a provider. No VM state, hosted process termination, latency, capacity or bill is measured.

Agent prompt: Run the local adapter check. Explain why exit 1 is expected twice, how a lost result differs from a failed assertion, and who owns cleanup after the command stream expires.
