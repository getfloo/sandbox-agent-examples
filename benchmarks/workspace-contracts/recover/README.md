# Can a customer reopen a coding workspace after the app restarts?

Give each customer one durable reservation. Keep the Agent Computer ID on the server. [Floo limits](https://getfloo.com/docs/guides/sandbox-limits#can-i-give-each-customer-one-workspace-and-recover-it-after-a-restart) apply to the org. Your application decides which signed-in users can open each workspace.

Run from the repository root with Bash and uv.

```bash
bash benchmarks/workspace-contracts/recover/check.sh
```

Expect ten passing tests. Setup can download Python 3.12 and the hash-pinned [floo-sandbox 0.7.0 wheel](https://pypi.org/project/floo-sandbox/0.7.0/). The tests start with an empty environment except for PATH and a temporary HOME. The SDK talks to an in-memory substitute with socket connections blocked. No credentials or running machines are needed.

## What to save

The [app policy](seats.py) assumes one fixed Floo org and app. In a shared database include both in keys and authorization checks. The fixture takes a synthetic verified subject. A real app must authenticate the request before supplying that subject. Only the coordinator can record a returned ID or acknowledge termination.

| Event | App action |
| --- | --- |
| Two members ask at once | Commit one pending row before dispatch. A second request cannot spend the same slot. |
| The SDK returns a handle | Save its ID with the customer and operation. The fixture assumes a previously approved checkpoint and simulates its bytes. |
| App restarts | Check current membership, load the ID, call `from_id`, check `poll()` and read the approved file. Recheck access before returning the bytes. |
| Create or session outcome unknown | Keep the slot pending. A new name match could identify a replacement. Stop for reconciliation if the original ID cannot be established. |
| Termination response missing | Keep the slot in closing state. Release only on confirmed termination of the recorded ID. |
| Customer starts again | Generate a fresh attempt name. Retain the old row to reject late callbacks and replays. |

The [tests](check.py) use a new Python process for restart. They simulate reassignment, revocation during a read and another machine under the old name. A finished handle or altered checkpoint stops recovery. The test never reads or terminates the name-only candidate.

## Which requests repeat?

For an injected connection timeout on the create response, this Python SDK sent one binary create with no idempotency key. When the first session reply was lost, the SDK requested the same session again. Losing all three session replies raised `ConnectionError` after one create. A missing response can leave a real workspace consuming quota or incurring charges. [Check the original attempt](https://getfloo.com/docs/guides/troubleshooting#what-if-i-lost-the-reply-when-creating-an-agent-computer) before retrying.

These cases use private transport hooks only for testing. They demonstrate the app's recovery policy and SDK requests under injected failures. They cannot establish hosted isolation, automatic reconciliation, recovery time or billed usage. The sample sets a 600-second lifetime for its mock create. An app restart during that lifetime differs from recovering after the workspace ends.
