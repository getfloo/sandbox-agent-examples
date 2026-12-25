# How can a customer download a large result after the job ends?

From the repository root with Python 3.10 or later, run the local transfer checks.

```bash
python3 benchmarks/export-stream/check.py
```

Expect five tests. The program copies **2,000,017 bytes** using 31 reads of up to 64 KiB. The destination survives removal of the source. A missing byte, extra byte, changed byte and an excessive declared length leave the previous result intact.

The local temporary file and rename model a single writer. For an object store, use a private attempt key and publish a pointer only after verification. Authorize each download against the current owner and revision. A signed URL can be reused before expiry.

The **2,000,000,000-byte** calculation allocates no full-size fixture. A source that fills every requested buffer needs 30,518 data reads of at most 64 KiB, plus an end check. These reads are local buffer counts. Network calls and billable operations depend on the transfer protocol.

Agent prompt: Compare the sample size with the modeled file. Explain why a truncated download must never replace the previous accepted object, and which usage records are needed for a full price.

## Can the caller retrieve a CSV when the transform has no outbound access?

Run from the repository root with uv, Docker running Linux containers and a local `python:3.12-bookworm` image. Setup can download Python and the pinned SDK. The test never pulls a container image.

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/export-stream/offline_csv.py
```

Expect eight passing tests. The local container runs the fixed Python transform with `--network=none` and checks that no non-loopback interface is up. Two synthetic entries for account A total 200 cents. The fixture passes the input and output over stdin and stdout. No workspace or credentials are mounted.

The second check exercises `transform(app)` through the released Python SDK with a simulated service. It inspects the blocked-network create request, checks that the same program and input are submitted, and returns the local result. The caller reads the expected path after a successful exit and requests termination on success and failure. No Floo service or hosted policy is tested.

A symlink and a 65-byte declaration fail before download. A truncated result, wrong account and growth after the size check fail after download. The 64-byte limit is a preflight for one finished writer. A mutable file can grow between calls, and `sb.open(path, "rb")` in 0.7.0 fetches the content before the first `read(1)`. Use a separately bounded transfer for untrusted producers.

Agent prompt: Which failures prevent any read, and which only prevent release after the bytes arrive? Separate the Docker network check from the SDK request.
