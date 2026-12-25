# Which state and results survive a job?

Run each section from the repository root. These local checks use synthetic data and no provider credentials. uv may download packages. They measure no hosted performance.

## Can I reuse an unsaved DataFrame after five minutes?

With uv, run:

```bash
uv run --no-project --python 3.12 --with pandas==2.3.3 python -IB benchmarks/job-boundaries/frame.py --wait 300
```

Omit `--wait 300` for an immediate check. The first request creates an unsaved column and a random marker. The second reads both without reconstructing them. The object identity must match and the change must be -400. A fresh interpreter gets the original CSV without either field. This test keeps a local process running. It does not pause a virtual machine.

## Which ports and terminal operations does the client request?

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/job-boundaries/client.py
```

A mock transport checks ports 3000 and 8000. Six local application decisions cover a guest, reader and admin. The client queues an interrupt byte, drains stdin and sends a 32 by 110 resize to a fake process. No listener, browser or user authentication is involved.

## Does a terminal receive Ctrl+C and does group termination reach every process?

With Docker and a local Python 3.12 bookworm image:

```bash
docker run --rm --pull=never --network none --read-only --user 65534:65534 -i python:3.12-bookworm python -IB - < benchmarks/job-boundaries/terminal.py
```

Expect two Linux tests. The PTY foreground receives a resize and interrupt. In a separate test the supervisor handles a group termination signal at timeout, observes its separate-session child's CPU clock advance, and reaps the child. This demonstrates local process semantics only. It does not test a hosted kill path or prove delivery through a browser terminal.

## What if the log viewer stops reading?

```bash
python3 benchmarks/job-boundaries/logs.py
```

Two collectors write bounded files while a synthetic producer writes 4 MiB per stream. The viewer waits until exit. Both digests must match and losing one byte must fail. The producer is local and the collectors keep reading.

## Can I retain a signed report and fork SQLite safely?

Use Python 3.12 and OpenSSL 3 or later on macOS or Linux.

```bash
python3 benchmarks/job-boundaries/results.py
```

Three tests use disposable local files. A missing or corrupt last result leaves the prior manifest current. A trusted controller signs a report with an ephemeral key and rejects a changed report or an expired access window. Day 30 is a simulated time boundary, not a deletion event. A SQLite backup excludes a concurrent uncommitted edit. Independent writes leave the original at 2 and its copy at 3. The manifest switch assumes one publisher and immutable completed attempts.

## Can a Rust cache reuse work without mixing owners?

Use Python 3.10 or later and a locally installed Rust toolchain with Cargo.

```bash
python3 benchmarks/job-boundaries/cargo.py
```

A tiny crate builds offline. Cargo reports fresh false, true, false for projects A, A, B and all three binaries return 42. The test separates directories. Only a trusted controller can decide which storage each caller can access. Never share writable compiler output across trust boundaries.

## Can an urgent fix go first and can I inject a delayed reply?

On macOS or Linux with Python 3.12 or later:

```bash
python3 benchmarks/job-boundaries/schedule.py
```

Two separate tests exercise an application queue and a local datagram socket pair. With both slots busy, an urgent fix waits for a release, then starts before 500 queued jobs. Two processes exchange five numbered messages. The responder waits at least 300 ms for each reply it sends and skips replies 2 and 4. It does not modify a network interface or measure packet loss.

Agent prompt: Explain which state the controller must preserve, what a fresh process can read and which assertions need a real hosted run.
