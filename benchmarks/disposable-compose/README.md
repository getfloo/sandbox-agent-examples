# Run a Docker build and a disposable Postgres integration test

Use a trusted local checkout, Python 3.10+, a local Linux Docker engine with Buildx, Docker Compose v2 or later with `up --wait`, and a local `postgres:16-alpine` image. Check the engine and builder are local first. A Unix socket can forward to a remote service. Setup may require an image download.

From the repository root run

```bash
python3 -B benchmarks/disposable-compose/check.py
```

Expect these fields followed by elapsed seconds for each local attempt.

```text
expected=2:201 actual=2:200 exit=42 cleanup=ok
expected=2:200 actual=2:200 exit=0 cleanup=ok
```

Each attempt builds a client image and starts Postgres on an internal Compose network with no published ports. After the database passes its health check, a second container creates a table, seeds two orders, backfills a required status and adds a pending order. The client checks the paid count and total in cents. A stale database fails at table creation.

The first expectation is deliberately wrong. The script succeeds only if it observes that failure and the next attempt passes. After each attempt it checks for leftover project containers, network, volume and local client tag. The base image and build cache are retained. If interrupted during cleanup, use the printed project name to inspect that project before removing its resources.

Measure from the start of the build through cleanup. The script excludes preflight, downloads and queue time. Local timings cannot establish hosted throughput, VM disposal or cost. Record the base image digest and cache state before comparing two runners.

## Choose where to run the suite

- [Agent Computers](https://getfloo.com/docs/guides/sandbox-options#what-if-the-integration-suite-needs-docker-compose) suit an interactive build. Verify the Compose plugin separately from Docker.
- [GitHub Actions runners](https://getfloo.com/docs/guides/github-actions-runners#the-image) include Docker, Buildx and Compose for trusted jobs. Treat job code as privileged within the VM. This local test does not use sudo, mount a Docker socket into a container or exercise a hosted runner.

Agent prompt: Explain why exit 42 is required on the first attempt. Check both cleanup records and distinguish a clean database from proof of a fresh VM.
