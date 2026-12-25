# How do I verify 200 private PDFs without mixing customer results?

Give each parser one input and a fresh directory. The calling app decides which customer owns each result. A filename or an invoice number alone cannot tell you that. This fixture uses two synthetic customers with the same 100 invoice numbers. Every input is called `input.pdf` and every worker writes `result.txt`.

Run from the repository root with Bash and uv. Setup can download Python 3.12 and a hash-pinned [pypdf 7.4.2](https://pypi.org/project/pypdf/7.4.2/) wheel. No documents, accounts or service keys are needed.

```bash
bash benchmarks/private-pdf/check.sh
```

Expect eight passing tests and these two lines.

```text
200 verified PDFs | 4 slots | 201 attempts | 1 rejected transfer | 200 duplicates ignored
sorted manifest sha256 5fcfd9237d94e27ae40c8f1774fbd72593c48b56cc502858db2c7b623b88eef8
```

## What counts as success?

- The [controller](batch.py) generates 200 one-page text PDFs. It knows the owner, invoice number and expected amount in cents before any parser runs. Real private jobs need their own quality checks.
- Up to four fresh Python processes run at once. Each [parser](extract.py) checks its working directory, parses a real text layer and returns the input digest and one row. The controller verifies the complete bytes under the assigned key. It rejects duplicates as new work and requires every expected key before publishing the digest.
- The south invoice 007 response loses one byte after the temporary workspace disappears. Only that task runs again. If the verified original still exists, retry the transfer first.
- The [negative tests](test_batch.py) swap customers, edit a price, change a digest, inject a stale key, repeat an ID, omit a result and leave a file in the next directory. One test combines two equal-length PDF revisions across a simulated 4 MiB boundary. The controller rejects the mixed input before parsing and accepts the intact version.

## What should run in a sandbox?

Choose a separate Floo Agent Computer per document when each parser needs its own disk. Put the parser in the image. Keep Storage credentials and the job ledger in the app. Pass one authorized input, block outbound networking when the task needs no external services and save the verified result before terminating the workspace. [Check current limits](https://getfloo.com/docs/guides/sandbox-limits) before setting the queue width.

This replay exercises local routing, file hygiene and extraction. Local processes under the same user can reach other paths. The test cannot prove a security boundary, hosted concurrency, throughput, OCR quality or billing. Use only the generated fixtures. The 4 MiB split is a test input, independent of provider behavior.

Agent prompt: Run the batch. Explain why north invoice 007 cannot replace south invoice 007, why 200 deliveries alone do not establish completion and when a failed transfer requires another parse.
