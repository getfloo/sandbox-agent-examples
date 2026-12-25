# What survives when a coding agent disconnects?

A saved C file declares `saved_total`. The editor changes the function to `draft_total` in memory. Ask a real clangd process which symbol it sees, then change one thing at a time.

Run these commands from the repository root with Python 3.10 or later and clangd on PATH. Tested on macOS with Apple clangd 21. The example uses temporary files, local child processes and a read-only listener on an ephemeral loopback port. No credentials or hosted resources are needed.

```bash
clangd --version
python3 benchmarks/editor-recovery/editor.py
python3 benchmarks/editor-recovery/workers.py
python3 -m unittest discover -s benchmarks/editor-recovery -v
```

Expect seven passing tests and these two results.

```text
PASS reconnect=draft_total restart=saved_total resend=draft_total saved_restart=draft_total
PASS workers=2 slots=1 confirmed_exit=1 resumed=1 receipts=2 editor_unchanged=yes
```

## Which connection closed?

[editor.py](editor.py) is the Language Server Protocol client. It opens the document, sends an unsaved edit with `didChange` and queries `textDocument/documentSymbol`. A tiny HTTP handler lets a second connection ask that same client about the same synthetic document. The editor keeps both pipes to clangd open.

| Event | Symbol returned | Who still holds the edit? |
|---|---|---|
| Close HTTP and open another connection | draft_total | The original editor session |
| Close the HTTP listener | draft_total via the existing pipes | The original editor session |
| Shut down clangd, open the file in a fresh session | saved_total | Only the simulated editor has a separate draft copy |
| Resend that copy | draft_total | The new session |
| Save the file and start a third session | draft_total | Disk |

The HTTP client reconnects to the surviving bridge. No new LSP client attaches to an old stream. The bridge can disappear independently of the server. Closing the actual client pipes can end clangd. Save the draft or keep a separate copy if you need to reconstruct it.

## What happens when a worker exits mid-job?

[workers.py](workers.py) uses two worker processes, one SQLite permit and a separate editor process tree. A reads the saved symbol and commits a checkpoint. B cannot claim the slot. A exits deliberately before publishing the result. B still cannot claim it. The surviving supervisor checks the child exit code before releasing A's exact generation. A replacement checks the input digest and expected symbol, commits A's receipt, then B finishes. A replay cannot claim completed work. Both receipts refer to the same saved revision.

The permit is an application rule. It gates reads in this example, with a fixed input and no delegated work. It does not represent VM capacity. The tests reject stale releases, stale writes, wrong jobs, changed input and a corrupted symbol. A lost network connection alone cannot establish worker exit. A real app also needs authenticated ownership, immutable input revisions and a way to reconcile remote work.

This local check exercises no hosted tunnel, standby, VM pause, host restart, billing or latency. See [Floo's documented state boundaries](https://getfloo.com/docs/guides/sandbox-performance#what-survives-between-commands).

> Agent prompt: Run both replays. Identify which process owns the unsaved text, what survives the first restart and what keeps the second worker from taking a slot too early. Show the failing check if the saved revision changes.

## Can one language server follow two builds?

With Python 3.10+, clangd and cc on arm64 or x86-64 macOS or Linux, run this from the repository root.

```bash
python3 benchmarks/editor-recovery/builds.py
```

One clangd process sees document versions 2 and 3 through the same pipes. The first binary returns 1 for 41. The second returns 0 for 42. Each JSON line includes the compiler target triple, reported machine, target macro and binary SHA-256. A machine/target mismatch stops the check. Matching labels cannot rule out emulation. Confirm native worker placement separately.

## Can a late diagnostic hide a new error?

Run with Python 3.10+ and a clangd that sends document versions in diagnostics.

```bash
python3 benchmarks/editor-recovery/diagnostics.py
```

One clangd process reports an error at version 2, a clean edit at 3 and another error at 4. The client delays delivery of the error from 2 and the clear from 3. It rejects both, plus a different connection, a different file and a missing version. The [protocol](https://microsoft.github.io/language-server-protocol/specifications/lsp/3.17/specification/#textDocument_publishDiagnostics) makes the version optional. If it is missing, run a separate check on the saved revision before accepting the edit. This exercises a local editor policy. The server returned replies in order.
