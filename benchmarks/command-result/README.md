# Did the test pass when the tool call succeeded?

From the repository root, run with Python 3.9+ on Linux or macOS. No credentials or packages required.

```bash
python3 benchmarks/command-result/replay.py
python3 -m unittest discover -s benchmarks/command-result -v
```

```text
failed -> timeout -> reconcile -> accepted
verified bytes 1048602 12
```

The two real Python runs differ by one operator. Both print a passing unit at the end of stdout. The first exits 1. The second exits 0. The driver injects a timeout and a lost reply as separate decisions. It models the last MiB of each stream in a synthetic MCP result. It never contacts a provider.

To inspect the files, run once with a fresh destination.

```bash
python3 benchmarks/command-result/replay.py --save ci-evidence
```

Compare `ci-evidence/after.json` with `ci-evidence/after/out` and `ci-evidence/after/err`. Each stream has a byte count and SHA-256 digest. The test changes a byte outside the visible tail and requires rejection. The full stderr includes a non-UTF-8 byte.

The controller owns the receipt and verifies the source revision, command, attempt, exit code and both raw files. Keep that record outside the job's write access in a real system. This local fixture trusts its child, uses separate directories and provides no isolation or distributed lock. A receipt checks integrity from capture onward. It cannot prove that a test wrote all expected results.

Agent prompt: Run the replay, identify which test failed despite the PASS line, and verify the repaired attempt against both saved streams. If the reply is missing, reconcile the original attempt before retrying. Never infer a pass from a restored file.
