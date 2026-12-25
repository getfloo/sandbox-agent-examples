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

These 200 PDFs have selectable text. [Run the mixed-page OCR test](mixed/) to catch a missing scan between two text pages.

## What counts as success?

- The [controller](batch.py) generates 200 one-page text PDFs. It knows the owner, invoice number and expected amount in cents before any parser runs. Real private jobs need their own quality checks.
- Up to four fresh Python processes run at once. Each [parser](extract.py) checks its working directory, parses a real text layer and returns the input digest and one row. The controller verifies the complete bytes under the assigned key. It rejects duplicates as new work and requires every expected key before publishing the digest.
- The south invoice 007 response loses one byte after the temporary workspace disappears. Only that task runs again. If the verified original still exists, retry the transfer first.
- The [negative tests](test_batch.py) swap customers, edit a price, change a digest, inject a stale key, repeat an ID, omit a result and leave a file in the next directory. One test combines two equal-length PDF revisions across a simulated 4 MiB boundary. The controller rejects the mixed input before parsing and accepts the intact version.

## What should run in a sandbox?

Choose a separate Floo Agent Computer per document when each parser needs its own disk. Put the parser in the image. Keep Storage credentials and the job ledger in the app. Pass one authorized input, block outbound networking when the task needs no external services and save the verified result before terminating the workspace. [Check current limits](https://getfloo.com/docs/guides/sandbox-limits) before setting the queue width.

This replay exercises local routing, file hygiene and extraction. Local processes under the same user can reach other paths. The test cannot prove a security boundary, hosted concurrency, throughput, OCR quality or billing. Use only the generated fixtures. The 4 MiB split is a test input, independent of provider behavior.

Agent prompt: Run the batch. Explain why north invoice 007 cannot replace south invoice 007, why 200 deliveries alone do not establish completion and when a failed transfer requires another parse.

## Can I release the complete export?

Check every document against the current viewer's permissions before returning the first byte. This example holds the whole owner export if even one document is unavailable. The other owner's export can still proceed.

Run a separate small test on macOS or Linux with Bash, uv and a local Docker engine running Linux containers. Setup can download a pinned Python image, Python 3.12 and the same hash-checked parser wheel.

```bash
bash benchmarks/private-pdf/release.sh
```

Expect ten passing tests. Only use the generated documents. The [tests](test_release.py) run four one-page text PDFs in two local slots, a retry and a separate page with a malformed invoice row. They use the same [parser](extract.py) as the 200-document check.

- Each container gets one PDF over stdin, a private writable directory, read-only code and dependencies and no network. The harness checks removal by container ID. It sets [OMP_THREAD_LIMIT](https://tesseract-ocr.github.io/tessdoc/FAQ.html) to 1 and verifies the setting in the child. It does not run OCR.
- The controller cancels the first north 007 attempt after parsing but before acceptance. Only that input runs again. The old result cannot satisfy the retry.
- The [controller](release.py) checks the exact owner, invoice, source digest, attempt and output digest. It rejects swapped bytes, missing or duplicate IDs and a different viewer. The synthetic policy caps each result at 81 bytes and each export at 162 bytes. A third row fails the entire export.
- Expiry removes the named in-memory result and receipt. The example retains synthetic expected answers for testing. It makes no secure erasure or hosted access-control claim. A shared service needs authenticated identities, serialized policy and release decisions, and separate cleanup for stored artifacts.

For the separate 200-document model, assume 201 attempts each use a full small vCPU for three seconds and stay attached at the CPU floor for five more. At [Floo rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing), VM credits per released document rise from 0.00007014 to 0.00014028 when only one of two 100-document exports is released. There is no per-document figure with zero releases. These illustrative compute costs exclude other charges and do not measure the local or hosted jobs.

Agent prompt

> Run the local release test. Explain why the viewer cannot download a partial north export, when the south export can proceed and which costs remain after revocation. Use only generated documents.
