# When can a reviewer see the right preview?

A coding agent changes shipping on a $50 order from 599 cents to zero. The first four navigations all return HTTP 200. Only the fourth shows the expected revision and price together.

## Run the check

From the repository root, use uv to install Chromium and run the replay. Setup needs internet access to fetch any missing dependencies. The check itself uses offline browser contexts, a synthetic sign-in button and intercepted responses at `preview.invalid`. No credentials, provider or hosted tunnel are involved.

```bash
uv run --no-project --python 3.12 --with playwright==1.58.0 python -m playwright install chromium
uv run --no-project --python 3.12 --with playwright==1.58.0 python benchmarks/browser-evidence/preview/review.py
uv run --no-project --python 3.12 --with playwright==1.58.0 python -m unittest discover -s benchmarks/browser-evidence/preview -v
```

Expect ten passing tests. Local times vary. Read the four labels in order.

| HTTP 200 | What Chromium sees | Decision |
|---|---|---|
| 1 | Sign-in button | Complete the synthetic sign-in once. Stop if it repeats. |
| 2 | `review-7`, shipping 0 cents | Reject the old build even though the price is right. |
| 3 | `review-8`, shipping 599 cents | Reject the right build with the old price. |
| 4 | `review-8`, shipping 0 cents | Record the first correct page for this reviewer. |

Two fresh profiles then request the same URL. The signed-out visitor must receive the fixture's exact sign-in page and the removed reviewer its denial page. Even hidden quote data in a denial body fails. This checks fixed fixture responses. Enforce real access on the server. Never rely on a client-provided role or a hidden element.

## Compare previews

Start a monotonic clock immediately before the first reviewer navigation. Browser setup and provisioning are outside this interval. Use one deadline, ten seconds here, for sign-in, reloads and the two remaining profiles. Record the elapsed time to the first correct page separately from the time all access checks pass. A missed deadline or access failure counts as a failed handoff.

For a provider comparison, keep the route, build, quote, initial sign-in state, region and deadline fixed. Separate fresh builds, running listeners and paused listeners. Record successes out of all attempts before reporting percentiles for successful runs. Track create and command times [separately](https://getfloo.com/docs/guides/sandbox-performance#persistent-sandboxes). The [preview guide](https://getfloo.com/docs/guides/sandbox-preview-502#why-does-the-preview-still-show-the-old-result-after-tests-pass) covers reloading a stale server.

The replay measures a local check of rendered content. Hosted startup, network time, real identity checks and browser paint timings are outside its scope.

Agent prompt: Run the check. Give the removed reviewer the current quote inside a hidden element. Explain why the reviewer can see the right page and the handoff must still fail.

## Reuse a loopback port and change access

Run from the repository root with Python 3.12, Playwright 1.58.0 and its Chromium installed.

```bash
python3 -IB benchmarks/browser-evidence/preview/loopback.py
```

Three temporary servers take turns on one loopback port. Chromium sees HTTP 200 and `total 42` from all three. Compare the attempt and build digest with the expected pair. Only the third matches. The markers come from trusted test fixtures and cannot authenticate a server.

A second port serves an admin report. Keep the browser context and its synthetic session handle open. Both handlers check the current role on each request. Expect frontend/admin status pairs `200/200`, `200/403`, then `401/401` after downgrade and sign-out. The test checks the exact response bodies, including denials. Access changes cannot erase an earlier response.

A separate test gives the two services independent session stores. Isolated Chromium contexts present synthetic handles to each local listener. The correct service returns 200. The other service returns 401. Rotating the admin session leaves the existing frontend session at 200, rejects the old admin handle with 401 and accepts the replacement. These headers are test fixtures. Do not share credentials across services.

Both listeners bind only to 127.0.0.1. This tests application behavior on a local machine. No public port, hosted access policy or cloud job is involved.

A fresh Chromium context tests a redirect with two local listeners. The test intercepts two exact GET paths. It uses [Playwright route.fetch](https://playwright.dev/python/docs/api/class-route#route-fetch) with `max_redirects=0` and fetches only one fixed report URL after checking the first 302. It serves the approved bytes under the original page URL. Chromium must render `total 42` with the current build and attempt.

A redirect to a different port on the same host and a second redirect from the approved report each get a synthetic 403 from the test. The other listener receives zero GETs. This is an assertion for these fixture paths. It does not enforce network isolation for arbitrary browser code or prove hosted routing.
