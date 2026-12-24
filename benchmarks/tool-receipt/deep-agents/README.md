# Can a Deep Agents tool return the right file?

Use the [released FlooSandbox adapter](https://docs.langchain.com/oss/python/integrations/sandboxes) to upload two files, execute one fixed Python report and download the result. The example prepares both files through `upload_files` before the first command. A zero exit code with a stale file fails.

## Run locally

Use Git and uv in an empty directory. Setup downloads the code and Python packages. No credentials, LLM calls or hosted sandbox are required.

```bash
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples/benchmarks/tool-receipt/deep-agents
uv run --no-project --python 3.12 --with langchain-floo-sandbox==0.0.1 --with deepagents==0.7.56 --with floo-sandbox==0.2.0 check.py
uv run --no-project --python 3.12 --with langchain-floo-sandbox==0.0.1 --with deepagents==0.7.56 --with floo-sandbox==0.2.0 -m unittest -v test_check
```

Expect six passing tests and these lines.

```text
Local: upload -> upload -> execute -> download -> terminate
Verified total: 400
```

## What ran?

[report.py](report.py) uses the published `FlooSandbox` backend. It uploads 125 and 275 and a Python program, runs the command with a 30-second timeout, then requires exactly `b"400"`. The caller owns cleanup. One tool call can involve several file transfers.

[check.py](check.py) substitutes a local service for the Floo API and checks that the SDK requests one small sandbox with a 300-second lifetime, blocked outbound network access and no environment variables or secrets. It runs only the supplied script in a temporary directory with the local Python interpreter. It checks the termination request on success and failure.

This fixture provides no isolation for arbitrary code. It does not test hosted networking, VM attachment, latency, billing or a live agent. The timeout and failure responses are injected. The [tests](test_check.py) cover a partial upload, nonzero exit with an existing file, timeout, missing download and stale content.

## Run the report in an Agent Computer

The [hosted example](https://getfloo.com/docs/guides/langchain-floo-sandbox#run-python-and-verify-the-downloaded-file) uses a Floo API key and incurs usage. A small sandbox fits Starter when its slot is free. Keep credentials in the caller. Save the verified bytes before terminating the sandbox.

**Agent prompt** Run only the local commands. Identify the adapter method that requests a command, explain why an exit code cannot verify the report and list the hosted properties that remain untested.
