# Can a Capy thread wake on the same disk with a new token?

Choose a [documented Capy dock](https://docs.capy.ai/docks) such as [Modal](https://docs.capy.ai/docks/modal) or [boxd](https://docs.capy.ai/docks/boxd) for a working setup today. This is a local design check for a possible Floo adapter. **Do not install it as a connector.** It has no dispatch executable, live provider or Capy connection.

From the repository root with [uv](https://docs.astral.sh/uv/), run

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -B benchmarks/workspace-contracts/dock/check.py
```

Setup can download Python and the SDK. Expect 18 passing tests. All credentials and files are synthetic. Keep real secrets out of the fixture.

## Which sizes pass the check?

The mock refuses to round up a request. [Capy’s six presets](https://docs.capy.ai/machines#specs) all fail this rule. Assuming 1,024 MiB per displayed GB, the pinned SDK selects 2, 4 and 8 vCPUs for Small, Medium and Large, twice the requested count in each case. The larger three exceed 16 GiB. A CPU request and limit pair gives the same result as a single number.

The seven positive controls use [Floo's standard sizes](https://getfloo.com/docs/guides/sandbox-sizes#size-a-sandbox). Matching a nominal shape cannot certify a strict CPU cap or guarantee a reservation. Check [CPU bursts](https://getfloo.com/docs/guides/sandbox-sizes#use-idle-cpu). The synthetic thread uses 2 vCPUs and 4096 MiB. No Capy preset or live connector is configured here.

## What the replay checks

[MockDock](mock_dock.py) accepts synthetic [dispatch events](https://docs.capy.ai/docks/custom). Each call returns an exit code and a JSON-compatible object. One process serializes calls. SQLite records the trusted tenant, dock, thread, requested resources, image, machine ID and unresolved launch. The tests reopen that database in a new dispatcher instance. The simulated provider and its files stay in memory. The fixture records fake launch fields so the tests can inspect them. A connector must never log or journal tokens.

- **First start and wake.** The first start saves the 2 vCPU, 4096 MiB selection. A wake ignores the smaller defaults, keeps the same files under `/workspace`, `/home/user` and `/opt/tools`, removes the synthetic saved token and uses only the new launch fields. It reports `created: false`. A busy agent, missing credential, repeated token, blocked removal or uncertain boot stops the operation.
- **Pause and status.** Agent exit alone leaves the mock VM running. A confirmed stop includes a timestamp. A simulated 121-second stop fails. The fixture refuses to relaunch over paused process memory. Repeating a stop on a stopped disk succeeds.
- **Recovery.** A lost launch reply leaves a pending record. Even after the VM reports idle, the new dispatcher refuses a second launch and deletion until the result is reconciled. The fixture has no automatic resolution for uncertainty. A wrong tenant, changed image, missing root access or changed machine size blocks a wake. Shared thread IDs in separate tenants reopen different records.
- **Inventory and deletion.** List and delete use the dock and thread together. Exit 2 requires confirmed absence on status. Missing ownership, lost create receipts and unknown isolation return 1. Unsupported snapshot operations return 3. A spawn requiring a snapshot fails.
- **Published SDK.** [The request test](check.py) replaces the Python 0.7.0 transport before looking up the app. It checks the image reference, root selection, name, size, per-command environment, pause and termination requests. The placeholder image tag is never pulled. The SDK sets tags after creation. Record a durable intent before creating a machine and reconcile an ambiguous result by identity before retrying. A missing tag cannot prove absence.

## What would qualify a hosted implementation?

Use a separate test dock. Keep the connector on an always-on Linux host. Confirm the actual Capy image boots the agent as root, reaches the gateway over outbound 443 and cannot reach another sandbox. Check disk capacity after cloning and installing tools. Verify a live second message leaves a long command intact.

Check the [machine state](https://getfloo.com/docs/cli/sandboxes) independently from the agent process. Floo [pause](https://getfloo.com/docs/guides/sandbox-lifetime#keep-processes-across-idle-time) can preserve background processes. Require the old agent to exit and confirm a disk-only stop before relaunching. Verify fresh credentials and the tunnel after a wake. Confirm the original files and tools, then verify deletion against provider inventory. Capy’s initial verification skips that wake. None of those hosted checks ran here.
