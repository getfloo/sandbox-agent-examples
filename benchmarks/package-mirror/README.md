# Can a coding agent fetch dependencies from one package mirror?

Check the outbound options your code sends before using a sandbox. Run these commands from the repository root with uv installed. Setup can download Python and the pinned public SDK. The replay needs no credentials, sends no package requests and creates no hosted sandbox.

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python benchmarks/package-mirror/mirror.py
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -m unittest discover -s benchmarks/package-mirror -v
```

Expect seven passing tests and the following lines.

```text
PASS SDK request: mirror.test only, no CIDRs
PASS simulation: mirror.test served once, other.test refused, no network
```

[The fixture](mirror.py) captures the serialized Python SDK create request before transport. The SDK encodes one hostname with no additional address ranges. It rejects a URL with a path and rejects combining the domain list with `block_network=True`. The interception uses private test helpers checked on 0.5.5 and 0.7.0.

A separate in-memory simulation serves fixed bytes for `mirror.test`, checks their digest and refuses `other.test` before a second mock read. It intentionally handles only this exact configuration. It cannot enforce a network policy or establish what a hosted request would reach.

For a [two-wheel install without mirror access](../runtime-checks/#install-only-approved-wheels), stage the complete lockfile and wheels separately. For an offline task, include dependencies in a trusted image and block outbound traffic for the commands. For a package install, use a hostname that serves the package index and the files it references. Review any separate download destinations. A domain rule cannot verify the package contents. Keep dependency versions and trusted hashes outside the agent's control. See [Floo's network options](https://getfloo.com/docs/guides/sandbox-network#limit-the-network).

> Agent prompt: Run the fixture. Identify which assertions exercise the SDK, which exercise the mock and why neither measures hosted network enforcement.
