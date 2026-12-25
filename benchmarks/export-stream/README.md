# How can a customer download a large result after the job ends?

From the repository root with Python 3.10 or later, run the local transfer checks.

```bash
python3 benchmarks/export-stream/check.py
```

Expect five tests. The program copies **2,000,017 bytes** using 31 reads of up to 64 KiB. The destination survives removal of the source. A missing byte, extra byte, changed byte and an excessive declared length leave the previous result intact.

The local temporary file and rename model a single writer. For an object store, use a private attempt key and publish a pointer only after verification. Authorize each download against the current owner and revision. A signed URL can be reused before expiry.

The **2,000,000,000-byte** calculation allocates no full-size fixture. A source that fills every requested buffer needs 30,518 data reads of at most 64 KiB, plus an end check. These reads are local buffer counts. Network calls and billable operations depend on the transfer protocol.

Agent prompt: Compare the sample size with the modeled file. Explain why a truncated download must never replace the previous accepted object, and which usage records are needed for a full price.
