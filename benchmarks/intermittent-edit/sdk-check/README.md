# Can I move an E2B file edit and test loop to Floo?

Use the same failing test on both clients. Require the same patch to pass again in a clean directory. The [adapters](../adapters.py) borrow their workspace. Only the caller that owns a disposable workspace ends it.

Run from the repository root with Bash, Git and uv.

```bash
bash benchmarks/intermittent-edit/sdk-check/check.sh
```

Setup downloads Python 3.12 if needed and installs [hash-pinned packages](requirements.txt) in a temporary environment. The [test](check.py) uses [E2B 2.68.1](https://pypi.org/project/e2b/2.68.1/) and [Floo 0.6.0](https://pypi.org/project/floo-sandbox/0.6.0/) with local transport replies. It needs no keys. Do not pass real sandbox handles to the test.

Expect ten passing tests and these lines.

```text
floo-sandbox 0.6.0 and e2b 2.68.1
local commands: 1, 1, 0 | clean reapplication: 3 cases passed
sha256 3dcd0003b568c164aa9cd4aa5d031142a25937c0c684e64da13e25ee0734e1dd
mock deadlines: Floo -1 | E2B TimeoutException | owner cleanup requested
```

## What changes in the Python loop?

| Operation | E2B | Floo |
|---|---|---|
| Write text | `box.files.write(path, text)` | `box.filesystem.write_text(text, path)` |
| Read text | `box.files.read(path)` | `box.filesystem.read_text(path)` |
| Launch the test | `box.commands.run("python3 -B check.py", cwd="/work", timeout=30)` | `box.exec("python3", "-B", "check.py", workdir="/work", timeout=30)` |
| Command exits 1 | Catch `CommandExitException` and retain `exit_code`, `stdout` and `stderr` | Read the streams and check `process.wait()` |
| Time runs out | The stream deadline raises `TimeoutException` | A reply marked timed out returns `-1` from `wait()` |
| End the owned test copy | Check the boolean from `box.kill()`. A missing ID returns `False`. | Use `box.terminate(wait=True)`. Preserve the ID if the reply is lost. |

Both command settings are 30 seconds. On E2B the client passes 30,000 milliseconds to the command stream. On Floo it sends 30 seconds in the run request. A stream timeout leaves the process outcome unknown. Check the job receipt and workspace before retrying. A missing Floo return code raises `NotFoundError` in this case. Keep command failures, transport errors and cleanup outcomes separate.

## What did the replay prove?

The test maps both workspace roots to `/work` and uses separate temporary directories. Supply a writable path for each real workspace. The E2B adapter defaults to `/home/user`. The Floo adapter defaults to `/work`.

The [original fixture](../replay.py) fails at 5,000 cents and the first edit fails at 4,999. At virtual second 40 the caller reads the saved edit and corrects it. At second 60 it retries. The test compares every file operation, the expected diff and the unchanged test file. It then reapplies each patch with Git on a pristine copy. A stale final write fails verification.

The local harness supplies E2B file HTTP replies and process events, Floo transport responses, synthetic deadlines and cleanup receipts. Only the fixed Python test and Git checks run locally. The clock skips the wait. Neither SDK connects to a provider. No VM state, hosted process termination, latency, capacity or bill is measured.

Agent prompt: Run the local adapter check. Explain why exit 1 is expected twice, how a lost result differs from a failed assertion, and who owns cleanup after the command stream expires.
