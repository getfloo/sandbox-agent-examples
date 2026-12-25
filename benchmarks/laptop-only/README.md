# Can a script reconcile private receipts without uploading them?

If nothing may leave the laptop, run the whole job locally. Use an offline VM for untrusted scripts, keep working directories outside sync and backup paths, and disable remote logging and model calls. Running a local CLI against a remote machine still sends inputs to that machine.

This example uses a trusted script, generated CSVs and a local Docker engine. It does not read your documents. There is no model call, upload or telemetry code in the example. A container test cannot verify what the host, Docker installation or device management software does.

## Prepare the public code and image

Use Python 3.10 or later, Git and a Linux container engine on macOS or Linux. Confirm that the [active Docker context](https://docs.docker.com/engine/manage-resources/contexts/) reaches an engine on your laptop. A Unix socket can forward to a different host. The program rejects explicit host and context overrides and non-Unix endpoints.

Do this setup with public inputs before disconnecting. The image must already be cached for the offline step.

```bash
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
docker context show
docker pull python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3
```

## Run offline from the repository root

```bash
python3 -IB benchmarks/laptop-only/demo.py
python3 -IB -m unittest discover -s benchmarks/laptop-only -v
```

Expect 12 passing tests and these lines.

```text
PASS: two selected files, one expected mismatch, strict export denied
PASS: loopback only, no host mounts, container and temporary folder removed
```

The [controller](demo.py) creates two receipts, a statement and an unrelated note. It reads two approved filenames and checks the exact bytes against a trusted manifest before using stdin. It rejects a replaced file, a link or a file over 4 KiB. The input folder and the Docker socket are never mounted in the parser.

The [parser](parse.py) runs as a non-root user with a read-only root, [no network](https://docs.docker.com/engine/network/drivers/none/), no Docker log driver and no automatic image pull. It checks for loopback alone before reading input. It compares receipt B at 2,450 cents with the statement at 2,500 cents. Missing or duplicate IDs stop reconciliation. The controller checks the 50-cent difference without printing the rows and removes the container and fixture folder. Cleanup does not prove secure erasure.

## What may go to a different machine?

- **Strict rule.** Nothing from the job, including a yes/no answer, file hash, exception text or screenshot. Keep even status output in a local terminal.
- **Public test data.** Reproduce the parser issue with independently invented rows and no original filenames, values or metadata. Review the code and inputs before any transfer.
- **Separately authorized summary.** The [tests](test_policy.py) model approval for a single Boolean field, exact bytes, recipient and purpose. Changing any of those invalidates approval. This is an in-memory policy illustration. A real app must authenticate the approver and check current permission. Even one bit can be sensitive. No test sends anything.

Agent prompt

> Use the cached image and generated fixtures only. Run both offline commands. Explain why a network-disabled hosted parser would still receive the document and which checks happen before the parser reads any rows. Never upload inputs, logs or results.
