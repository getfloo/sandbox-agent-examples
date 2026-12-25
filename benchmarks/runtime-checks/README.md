# What does a passing agent job prove?

From the repository root, run each section separately. The fixtures use synthetic inputs. No provider credentials or hosted jobs are needed.

## Reuse Chromium and replay the London clock change

In a Python 3.12 environment with Playwright 1.58.0 and its matching Chromium already installed, run:

```bash
python3 benchmarks/runtime-checks/browser.py
```

For a new environment, install [Playwright and Chromium](https://playwright.dev/python/docs/browsers) once when building the image. Use `python3 -m pip install playwright==1.58.0` and `python3 -m playwright install --with-deps chromium` in a supported Linux build. Keep the browser path readable by the job user.

Expect two fresh launches reporting Chromium 145.0.7632.6 on macOS and Linux amd64 or 145.0.7632.0 on Linux arm64 and local times `00:30 02:30 01:30 01:30`. Each offline context starts without the prior cookie. The page reads four fixed UTC instants in Europe/London. A browser version check does not establish an image cache hit, host isolation or image digest.

## Can two fresh jobs use one image without installing a browser?

Use uv and a local Docker builder with Linux containers on amd64 or arm64. Setup downloads public packages and the [Playwright Python base](https://playwright.dev/python/docs/docker). The two jobs have networking disabled and run only synthetic HTML. Use a trusted local Docker context and builder.

```bash
uv run --no-project --python 3.12 benchmarks/runtime-checks/browser_image.py
```

The script checks both platform recipes from floo-sandbox 0.7.0 against the pinned [1.58.0 digests](https://mcr.microsoft.com/v2/playwright/python/manifests/v1.58.0-noble). It builds for the local engine architecture once, then runs the same image ID in two disposable containers with read-only roots. Expect both London checks above and one local image ID. Add `--recipes-only` to skip Docker and browser execution. Neither mode measures a hosted build, cache hit or startup time.

## Install only approved wheels

Use Python 3.12 with pip and system timezone data on Linux or macOS. The first script checks one wheel. The second checks an app and its dependency in fresh targets. Never generate your approval hash from an untrusted download.

```bash
python3 benchmarks/runtime-checks/london.py
python3 benchmarks/runtime-checks/wheelhouse.py
```

The March 29, 2026 inputs skip 01:30. The October 25 inputs both display 01:30 with different offsets and folds. [wheelhouse.py](wheelhouse.py) runs pip download against a local directory standing in for a mirror, renames the directory, then installs from the staged files alone. The application requires clock-fixture 1.0 or later. The approved lock pins both packages to 1.0 with SHA-256 hashes. A Python audit hook stops pip on socket connect or address lookup.

```text
2 staged, 2 installed, London fold=1
rejected unpinned, changed and missing dependency
```

The replay uses synthetic wheels and no mirror credentials. It does not test a private route or a hosted firewall. [Check the Floo SDK network settings offline](../package-mirror/) before choosing between staging files and allowing a mirror hostname.

## Separate block and file entry failures

Use Docker with the local `python:3.12-bookworm` image. The script refuses to pull an image. It starts a disposable network-disabled container with three small temporary filesystems and a read-only root.

```bash
bash benchmarks/runtime-checks/disk.sh
```

Expect two ENOSPC errors and two peer readbacks. One mount runs out of blocks and another runs out of inodes while blocks remain. The script writes at most 32 pieces of 8 KiB per probe. This checks a local mount layout only.

## Distinguish a failed command from a memory diagnosis

Use uv to load the pinned client. Package setup can access the registry.

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/runtime-checks/status.py
```

A local child exits with 137 without allocating a large buffer. Simulated completed processes feed the real SDK. Expect 137, 137 and -1. No memory pressure or signal is generated.

## Compare interactive jobs alone and during a batch

```bash
python3 benchmarks/runtime-checks/compare.py
```

The synthetic sets have 20 cases each, identical 4 ms queue p95 and different 30 and 90 ms end-to-end p95. These are invented traces. A failed result counts against the denominator even when excluding it makes the tail look faster. The checker rejects incomplete, duplicate and inverted samples.

To supply your own data, pass `summarize(rows, expected)` a map of case IDs to known output strings and one final row per case with `case`, `result` (null on failure), `submit`, `admit`, `run`, and `verified` in integer milliseconds on one controller clock. Record the start of the test request as `run`. Include any retries before final verification. Each percentile uses nearest rank over correct cases. Keep size, image, warm state and input order matched. A slowdown alone cannot identify placement or CPU contention.

Agent prompt: Explain which check failed, which state is safe to reuse and what evidence is missing before making a hosted claim.
