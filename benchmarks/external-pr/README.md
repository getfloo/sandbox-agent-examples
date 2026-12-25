# Test an external pull request without passing controller credentials

Run a synthetic test in five disposable local Linux containers. Use only the supplied fixture. This is a controller regression test, not a sandbox for arbitrary pull requests. No GitHub event, Floo job, preview or privileged integration runs.

From the repository root on macOS or Linux with Python 3.10+, a local Docker engine running Linux containers and uv, run the following commands. Docker and uv may download dependencies. The container runs with networking disabled. The SDK transport responds locally.

```bash
ref=python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3
docker image inspect "$ref" >/dev/null 2>&1 || docker pull "$ref"
python3 -IB benchmarks/external-pr/check.py
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/external-pr/request.py
```

Expected output, excluding installation messages

```text
five fresh jobs removed: failed, passed, cancelled, expired, overflow
changed dependency: zero extra starts
retry recorded separately, stale approval and preview cleanup blocked
one exact report accepted, five invalid reports rejected
SDK mock: cleanup requested on cancellation
```

## What to copy into a controller

- Stage the exact source revision without Git metadata. The replay copies only [guest.py](guest.py) and a digest-checked module to two read-only mounts. Each job checks for a fresh scratch directory, rejected writes, absent credential variable names and only loopback up. A synthetic canary stays in the controller. No network probes run.
- Keep the first failure when a rerun passes. [check.py](check.py) injects both outcomes, then cancels a running process, expires another 200 ms after its ready line and stops collecting a 64 KiB stream at byte 4,097. Each attempt removes its own container by ID and checks for absence. A hard stop of the controller would need a separate reaper.
- Read one stored ZIP entry in memory. Reject truncation, extra entries, a member over 64 bytes, the wrong answer and a wire payload over 4 KiB. An exact answer checks format and content only. An untrusted job can fabricate it.
- Keep the repository, PR, revision and attempt in trusted controller records. The in-memory handoff simulates two repositories with PR 7. A passing retry cannot substitute for a clean first pass, grant review or delete a newer preview. Use an atomic conditional update in a shared database for concurrent controllers.
- [request.py](request.py) checks the serialized Floo Python 0.7.0 options including blocked outbound traffic and a 120-second lifetime. It injects a controller interruption and checks the termination request. Hosted isolation, lifetime enforcement and cleanup need separate verification.

Agent prompt

> Run the two local checks with the supplied synthetic files. Show which attempt failed, explain why a retry does not grant release approval, and identify the remaining hosted checks. Do not create cloud resources or pass credentials.

## Which changes can reach a privileged CI job?

Run the synthetic routing policy from the repository root with Python 3.10+.

```bash
python3 -IB benchmarks/external-pr/route.py
```

Expect 11 tests. A reviewed fork revision routes to isolated PR checks. A reviewed push on protected main routes to trusted CI. Nine denials call neither mock. They include a new revision after approval, a write token, an identity grant and access to a release cache.

This is a deliberately restrictive example for a trusted controller outside the PR. The revision, approval, permissions and protection flags must come from a trusted source. This script cannot enforce GitHub settings and it never runs a workflow. Keep fork code out of privileged jobs even after approval. See [GitHub secure use](https://docs.github.com/en/actions/reference/security/secure-use) and [Floo runner permissions](https://getfloo.com/docs/guides/github-actions-runners#public-repositories).

Agent prompt: Check which revision was approved. Explain why changing only the runner label or getting approval does not make a fork safe to run with credentials.
