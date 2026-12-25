# Ten branches, one verified set of installed packages

Use Python 3.10 or later, Git and Docker with Linux containers on macOS or Linux. Run from the repository root. The checks use generated source, a synthetic wheel and a local npm tarball. No provider credential or model API is needed.

## Prepare the local images

The tests require these two images in the local Docker engine. Fetch them once if absent. The tests use `--pull=never` and disable networking in each container.

```bash
docker pull python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3
docker pull node@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f
```

## Check dependency reuse

```bash
python3 -IB benchmarks/branch-reuse/check.py
```

Expect four passing tests. [The controller](check.py) creates a Git commit and ten distinct local branches in independent clones. Up to three containers run at once. Each sees its own writable checkout at /work and the same installed dependencies and Node runtime on read-only mounts. The controller and Docker host are trusted. The fixture checks application behavior with its own code. It does not run arbitrary pull requests or prove hosted isolation, latency or billing.

| Question | What fails the check |
|---|---|
| Did all ten agents use the same installation? | A Python import or a Node require returns the wrong version, the dependency mount accepts a write, or any of the ten edits at the same path disappears. |
| Can a branch replace the trusted install? | An install script creates a marker, or the original file tree no longer matches the digest held by the caller. |
| What if one lock changes? | Any change to requirements.txt, package.json or package-lock.json passes preflight against the previous cache. |
| Can a large binary change without growing? | A final-byte change in a 16 MiB file or a swapped Node executable passes verification. |
| Which report belongs to the new build? | The old output survives in the new run directory. The caller keeps 7:1 separately, then checks for 7:2 and nine untouched version 1 results. |

A trusted builder installs a wheel with [pip hash checks](https://pip.pypa.io/en/stable/topics/secure-installs/) and an npm package with [npm ci](https://docs.npmjs.com/cli/v11/commands/npm-ci/) in offline mode. Both installations happen once per approved version. The example generates its locks from trusted inputs. In a project, review both locks and package sources before installation. Keep registry credentials out of the resulting files. Disabling npm install scripts does not prevent package code from running at import.

The digest covers sorted relative names and file contents. The fixture rejects symlinks. It assumes a single trusted publisher with no concurrent host edits. The [read-only mount](https://docs.docker.com/engine/storage/bind-mounts/) protects the cache from job writes. It does not protect it from a host writer. A hosted controller should pin an approved image, bind each run to a source revision and output key, and issue a new image when inputs change.

## Race two approvals and clean interrupted results

```bash
python3 -IB benchmarks/branch-reuse/approve.py
```

Expect five passing tests. The [local SQLite controller](approve.py) uses two connections, one current attempt per owner and a simulated lease clock. Two simultaneous approvals leave one receipt. The losing caller and a retry after expiry both read the committed decision. A stale attempt cannot replace the winner. A changed file or another owner cannot satisfy the check.

An exception rolls back receipt publication. Cleanup removes only expired staging rows for the selected owner. A newer attempt and committed output survive. User identities here are synthetic. Resolve the signed-in principal on the server before looking up a result. The transaction covers SQLite rows only. External delivery requires a separate acknowledgement.

Agent prompt: Run both checks. Show which inputs invalidate the shared install, which branch rebuilt, and which receipts survive interrupted cleanup.
