# Can a smolagents step reuse a Python variable?

Keep one Python process for the run. The first step adds 40 and 50 and prints 90. The next step calls `final_answer(total)` in the same process. Starting Python again in the same directory would lose `total`.

Run from the repository root with uv and Python 3.12.

```bash
HF_HUB_OFFLINE=1 PYTHON_DOTENV_DISABLED=1 uv run --isolated --no-project --no-build \
  --python 3.12 --with smolagents==1.26.2 --with floo-sandbox==0.7.0 \
  python -B benchmarks/smolagents/check.py
```

Expect eleven passing tests. Setup downloads packages. The tests need no credentials, model call or hosted Agent Computer. They run fixed snippets only. The local child process is **not a security boundary**. Never send model output, user code or secrets to this test transport.

## What runs where?

- [The executor](executor.py) implements the [released PythonExecutor interface](https://github.com/huggingface/smolagents/blob/d9d4e45ecc5cbf666399ddbf4236d8c4a283142f/src/smolagents/local_python_executor.py#L1670-L1686). Pass the instance as `CodeAgent(executor=...)`. It owns one disposable sandbox and terminates it on cleanup. The test calls `CodeAgent.run()` with two scripted responses.
- [The transport](local_service.py) replaces the Floo service below the SDK. The SDK handles app lookup, sandbox creation, command and stream objects, input buffering, chunked output and termination. A separate local Python process runs [the interpreter](worker.py) in a temporary directory for each session. The test checks the blocked-network request field. It cannot verify hosted isolation or network policy.
- [The tests](check.py) interleave two sessions with the same variable names and different answers. They check the final answer, logs, a mismatched response, a failing step, unsupported inputs and cleanup.

## Does a saved agent keep its executor?

Pass a fresh executor when you restore a trusted configuration. With smolagents 1.26.2, [`CodeAgent.to_dict()`](https://github.com/huggingface/smolagents/blob/d9d4e45ecc5cbf666399ddbf4236d8c4a283142f/src/smolagents/agents.py#L1769-L1801) records the default `executor_type="local"` when you pass only `executor=original`. Calling `CodeAgent.from_dict(config)` then creates a local executor. Stop before dispatching any code if the executor changed.

```python
with CodeAgent.from_dict(config, executor=fresh) as restored:
    if restored.python_executor is not fresh:
        raise RuntimeError("Unexpected executor")
    # Pass checked inputs to the new process here.
```

Only load configurations and tools you trust. The [restore test](check.py) creates its own configuration, stubs the model client and checks the fallback without running a step on it. The new executor receives both rows again. It has no access to the previous interpreter's variables.

## When should I restart?

| Event | Action |
|---|---|
| Another step needs the previous variable | Reuse the executor. Submit one step at a time. |
| A step times out or the caller cancels | Close the session and terminate its sandbox. The response deadline excludes cleanup time. |
| The process exits before answering | Stop. Verify external effects before any retry. A fresh session can receive a separately checked value. The example restores 90, without replaying the lost step. |
| Termination is unconfirmed | Keep the original handle for cleanup. Refuse new steps. |

This example supports JSON data and the default `final_answer` tool only. Each message is limited to 32,768 JSON characters and captured logs to 4,096 characters. These checks cover the example protocol, not hostile code. The example requests 120 seconds for the interpreter and 180 for the sandbox. Only the local response deadline is exercised.

For a hosted design, authorize one owner per disposable Agent Computer and budget for the [running process](https://getfloo.com/docs/guides/sandbox-lifetime). Verify cancellation, cleanup and [checkpoint recovery](https://getfloo.com/docs/guides/choose-resume-or-recreate-from-a-worker-checkpoint) before relying on it. This is a local integration example, with no built-in Floo executor type or hosted benchmark.
