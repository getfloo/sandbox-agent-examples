# Is the sandbox SDK too old or is one method missing?

Check the client before creating an Agent Computer. This local replay shows two different failures with the published `floo-sandbox` packages. Each recovered client saves a tiny program, reads it back and checks the bytes before running it locally. Expect `42` and exit code zero.

## Run

Use Bash, uv and Node 22.19 or later with npm. From the repository root run both checks or pass `python` or `node` to select one.

```bash
bash benchmarks/sdk-preflight/run.sh
```

Setup downloads any missing packages and Python 3.12. The script uses temporary directories, a wheel hash list and an npm lockfile. It leaves the project's installed versions alone. The checks use in-memory file transports and local interpreters. They need no credentials and send no requests to Floo.

## Diagnose the failure

| Case | Expected result | Next action |
|---|---|---|
| Python 0.2.0 request version passed to the compatibility check from 0.5.5 | `InvalidError` containing `too old for this server` | Check what pinned the client before upgrading. |
| Python 0.5.3 or Node 0.7.10 | The filesystem round trip passes. Calling `sb.open` raises `AttributeError` or `TypeError`. | Use `sb.filesystem` to write a whole file or upgrade for file handles. |
| Python 0.5.5 or Node 0.7.15 | Append succeeds, the original program is intact and the local result is 42. | Return to the [first command](https://getfloo.com/docs/guides/sandboxes#create-a-sandbox) in a compatible environment. |

The Python run executes two tests per client for 0.5.3 and 0.5.5. Expected errors count as passes only when the check sees the specified failure. The Node run checks both releases with strict assertions. The replay uses version-specific SDK internals to stand in for the service. It cannot tell you what a live endpoint accepts, how long a VM takes to start or what a command costs.

## Check your project

Run these in the same environment as the failing program. Use the Python interpreter that starts the app.

```bash
python3 -c 'import sys, floo_sandbox as f; from importlib.metadata import version; print(sys.executable, version("floo-sandbox"), f.__file__, hasattr(f.Sandbox, "open"))'
python3 -m pip check
```

```bash
node --version
npm ls floo-sandbox
node --input-type=module -e 'import { Sandbox } from "floo-sandbox"; console.log(typeof Sandbox.prototype.open)'
```

For a direct install, test an upgrade in a clean project first. Check the [SDK upgrade guide](https://getfloo.com/docs/guides/sandbox-options#upgrade-the-sdk) and [Modal file compatibility](https://getfloo.com/docs/migrate/from-modal#files-opened-with-sb-open). If a framework adapter requires an older SDK, preserve its dependency constraints. Use a separate environment for standalone commands.

Agent prompt: Reproduce the two errors. Explain why a successful file write can coexist with a missing file handle. Identify the pin that needs to change before trying a hosted job.
