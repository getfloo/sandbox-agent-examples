# Can two browser tabs approve the same request after a long wait?

Keep an exact action checkpoint in the app. Recheck the signed-in reader, current permission, approval expiry and request revision at execution. If the reply disappears, look up the original decision before taking any further action.

Run from the repository root with uv. If Chromium is missing, install it first with `uv run --no-project --python 3.12 --with playwright==1.58.0 python -m playwright install chromium`.

```bash
uv run --no-project --python 3.12 --with playwright==1.58.0 python -B benchmarks/browser-evidence/approval/review.py
uv run --no-project --python 3.12 --with playwright==1.58.0 python -B benchmarks/browser-evidence/approval/test_approval.py
uv run --no-project --python 3.12 python -B benchmarks/browser-evidence/approval/cost.py
```

Expect nine tests and these browser results.

```text
two tabs: expired 401, wrong reader 403, lost reply 503, one receipt, revoked 401
restart: no tabs or memo, receipt recovered, expired grant 410, access revoked 403
```

## What survived?

The [Chromium test](review.py) intercepts requests inside offline contexts. All identities are synthetic. A logical clock advances three hours while two tabs remain open. No external service runs.

- The unsaved memo stays visible after the login expires. Both tabs see the renewed cookie. The other reader cannot approve.
- The first click with valid authorization commits a local decision. Its simulated reply fails. The app recovers the exact receipt, and the second tab gets that same receipt. Two independent SQLite connections also race in the [tests](test_approval.py). Only one inserts a row.
- Relaunching Chromium with [Playwright storage state](https://playwright.dev/python/docs/auth) restores a cookie and local storage. The revoked cookie fails. Tabs, the unsaved memo and per-tab session storage are absent.
- A clean browser uses the checkpoint and a new synthetic login to recover the receipt. Approval expiry stops new execution. Revoking read access also denies the receipt.

The decision row is the only effect. The synthetic service keeps login and permission state in memory. A real service must authenticate the caller and check current authorization and the approved action together with the write. An external action needs its own idempotency and receipt checks. This test does not establish exactly-once external delivery. Keep session state private and [restrict trace reads](../#can-a-retry-reuse-the-cancelled-profile) separately.

## Should the tab stay open?

Choose [Floo process retention](https://getfloo.com/docs/guides/sandbox-lifetime#keep-processes-across-idle-time) for a background browser whose open tabs matter. A machine failure can still lose them. If the service can reconstruct the review from saved data, close Chromium and resume from the checkpoint.

The [calculator](cost.py) assumes 60 seconds total at two full vCPUs and 2 GiB plus a three-hour review. It includes 128 MiB of retained workspace for all 10,860 seconds. It uses [Floo compute rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing) and 0.0334 credits per GiB-month of [Storage](https://getfloo.com/pricing#pricing-schedule) over 730 hours.

| During review | Modeled credits including active time and workspace |
|---|---:|
| Attached at the 0.5 vCPU floor for three hours | 0.15951725 |
| Ten minutes on memory standby, then 1 GiB of metered paused state for 170 minutes | 0.00714689 |
| Close the browser, five warm seconds, then detach for 10,795 seconds | 0.00209017 |

An optional connected 512 MiB worker with 20 active seconds at one vCPU and the rest on memory standby adds 0.022875 credits. A worker-created child ends with its worker. No worker is included in the table. Replace assumed active time, standby and metered bytes with your own. Add any further startup, reauthentication and retry time, operations, transfers, model use and plan fees. This is a model. The local test does not pause a Floo VM or measure hosted time or billing.

Agent prompt

> Run the three commands. Explain why the second click returns the first receipt, which state was lost at restart and when the cheapest modeled option fails the task. Use only the synthetic fixture.
