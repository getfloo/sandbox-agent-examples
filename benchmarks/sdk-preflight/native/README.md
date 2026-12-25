# Will this wheel install before eight test jobs start?

Check the approved wheels once per target in the caller. Stop before creating test workspaces if only a source distribution or an incompatible wheel is available.

Run from the repository root with Bash, curl and uv (tested with 0.10.12).

```bash
bash benchmarks/sdk-preflight/native/check.sh
```

Setup fetches Python 3.12 if needed, [floo-sandbox 0.6.0](https://pypi.org/project/floo-sandbox/0.6.0/) and five [MarkupSafe 3.0.2 files](https://pypi.org/project/MarkupSafe/3.0.2/#files). The [file list](native-files.txt) pins their SHA-256 digests. The tests use a temporary directory, an offline resolver and simulated SDK replies. No credentials or Docker required.

Expect ten passing tests and these lines.

```text
blocked=cpu,python,libc,source-only,hash
mirror repair: SDK creates before=0 after=1 (mocked)
VM credits per pass (modeled): checked=0.0009375 retried=0.00121875
```

## Which input failed?

The [test](test_native.py) targets standard CPython 3.13 on Linux x86-64 with glibc 2.17 compatibility. The target comes from the example, independent of the laptop running it. Verify the architecture, Python ABI and system libraries for your own image.

| Available package | Action |
|---|---|
| CPython 3.12 on x86-64 | Select the approved 3.13 wheel or explicitly approve a different interpreter. |
| CPython 3.13 on ARM64 | Fetch the matching x86-64 wheel. |
| glibc wheels for a musl target | Use a compatible wheel or change the image and recheck. |
| Only the source archive | Stop. Even with its hash in the lock, the binary-only install refuses to compile it. |
| Correct name with changed bytes | Stop on the hash failure. |
| Restored approved wheel | Recheck, compare the staged extension with the wheel contents and send one mocked create. |

`uv pip install` uses `--python-version`, `--python-platform`, `--only-binary :all:`, `--require-hashes`, `--no-index` and a local mirror. Two controls also stage the correct wheels for 3.12 and ARM64. These are [wheel compatibility checks](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/). Before scaling out, exercise the native code in a matching runtime. For this package, importing the top-level module alone can use a Python fallback. Test the extension explicitly in that environment.

```python
import markupsafe
from markupsafe import _speedups

assert markupsafe._escape_inner is _speedups._escape_inner
assert markupsafe.escape("<") == "&lt;"
```

The Python client running under 3.12 sends a 3.12 base when the image is omitted. The example sets `Image.debian_slim(python_version="3.13")` explicitly. This selects the series. [Pin the full build inputs](../#can-i-rerun-the-exact-approved-dependencies) for reproducibility. The example passes the verified wheel to the local callback. Your app must supply those bytes to the real install and enforce the lock there. No image is built and no file is uploaded.

## Does one check pay for itself?

Model eight correct results on 512 MiB VMs at [Floo's published rates](https://getfloo.com/docs/guides/sandbox-sizes). Each success uses one full vCPU for 60 seconds and 12 warm seconds at 0.25 vCPU. Each failed setup uses 15 full seconds and the same warm time.

| Path | Total VM credits | VM credits per correct result |
|---|---:|---:|
| Check before launch, then eight successes | 0.00750 | 0.0009375 |
| Eight failed installs, then eight successes | 0.00975 | 0.00121875 |

The extra check must cost less than 0.00225 credits across the batch to reduce total cost with all else equal. If every wheel already fits, this model avoids zero starts. Include any extra worker time, builds, storage, file operations, model calls and plan changes in your own comparison. The tests model VM credits and make no timing or billing measurement.

Agent prompt: Run the local test. Identify the rejected target, show how restoring the approved wheel changes create calls, and explain why a matching filename alone cannot prove a native import.
