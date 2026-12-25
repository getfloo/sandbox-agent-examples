# Can I keep my Modal sandbox test loop on Floo?

Run the [two-revision guide](https://getfloo.com/docs/migrate/from-modal#run-two-revisions-in-one-sandbox) locally before changing your project's dependency pin. From the repository root, use Bash and uv.

```bash
bash benchmarks/sdk-preflight/modal-migration/check.sh
```

Setup downloads Python 3.12 if needed, the [two pinned SDK wheels](../wheels.txt) and [toml 0.10.2](requirements.txt). The wrapper runs in temporary environments with synthetic credentials. It replaces the SDK transport, writes each revision to a temporary file and runs it in a fresh local Python process. Use the wrapper for local testing. Running [the guide code](two.py.txt) on its own with a real key requests hosted compute.

Expect ten checks per SDK version and the following output.

```text
floo-sandbox 0.5.5 guide and installed control passed
4999 599
5000 0
VM credits per pair (modeled): 5s=0.000171875 60s=0.000458333
floo-sandbox 0.6.0 guide and installed control passed
4999 599
5000 0
VM credits per pair (modeled): 5s=0.000171875 60s=0.000458333
```

## Which parts can I keep?

The [test](test_migration.py) checks an existing app lookup, one create, two file replacements and commands, then termination. A stale second write returns 599 instead of 0 at the free shipping threshold. The loop rejects that result even with exit code zero. It also rejects a nonzero exit with correct output and a simulated timeout. Each path with a returned handle requests cleanup.

## Why is the import missing?

A second version reads the shipping policy with `toml.loads`. The controller has the package installed and a local requirements file. Neither appears in the default image recipe. The program fails in the empty local environment.

| Migration step | Observed in both Floo versions |
|---|---|
| Call Modal's [file helper](https://modal.com/docs/sdk/py/latest/modal.Image#pip_install_from_requirements) | No such method on the Floo image |
| Pass [requirements paths](https://modal.com/docs/sdk/py/latest/modal.Image#uv_pip_install) to `uv_pip_install` | Raises `InvalidError` before creating anything |
| Put `"-r", "requirements.txt"` in the package list | Raises `InvalidError` |
| Keep the image returned by `base.pip_install("toml==0.10.2")` and pass it as `image=` | The create recipe includes the pip install step. The original image stays unchanged. |

The test captures the install instruction and runs the same policy in two local environments. Only the one with the pinned wheel passes. The example tests one explicit dependency. It does not translate an entire lockfile, build an image, run a VM or execute Modal's SDK.

## How much does the wait change the cost?

The model uses one accepted pair of results, a 512 MiB VM, two five-second commands at one full vCPU and a 60-second gap at 0.25 vCPU while attached. Assume immediate detach after the warm window, immediate termination after the second command and no other billed VM time.

At [Floo's rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing), compute credits per pair are `(10 × 0.0525 + billed_gap_seconds × 0.01875) / 3600`. The two cases bill five or sixty seconds of the gap. The script runs without sleeping. This is a same-rate estimate, with no measured detach, latency, invoice or vendor comparison. Count extra starts, failed attempts, image builds, worker time, files, storage, model calls and plan charges separately.

Agent prompt: Run the wrapper. Explain why both the empty environment and a stale second write fail. Show which image contains the install instruction and which checks reject an incorrect free shipping result.
