# Can I share the replacement preview with the same reviewers?

One reviewer has lost access since the original preview. Restoring the same page with no sign-in exposes it to everyone. Copying the original member list readmits the former reviewer. Both mistakes still give the current reviewer the right quote.

Run from the repository root with Python 3.11 or newer. The replay uses the standard library and two temporary HTTP listeners on loopback.

```bash
cd benchmarks/intermittent-edit/handoff
python3 handoff.py
python3 -m unittest -v test_handoff
```

```text
Rejected: signed-out access
Rejected: former reviewer access
Passed: old 404, signed out 401, former 403, current 200 with review-8
```

The fixture models retirement by answering 404 at the original address. The replacement serves the same synthetic quote. Only the current member list passes. The verifier checks the denial bodies too, and requires the exact quote from the current reviewer request. Both listeners close on exit.

## Apply the check to a real review

1. After terminating the original sandbox, check its old link without credentials. Read the replacement address from the [new sandbox's declared port](https://getfloo.com/docs/guides/sandbox-network#open-a-port-to-the-internet). Confirm the address before signing in.
2. Use separate browser profiles for a signed-out visitor, a former reviewer and a current reviewer. Check the same protected path. A sign-in page can return 200. Only the current reviewer may see the quote for this build.
3. For a review URL that should follow a pull request across builds, use a [PR preview with App sign-in](https://getfloo.com/docs/guides/preview-environments#can-i-keep-prod-public-and-previews-private). Check membership first.

The identity header only selects test cases. Never trust a client-provided identity header for sign-in. The fixture uses synthetic status codes and tests the handoff logic locally. It does not exercise a browser session, a hosted tunnel or Floo App sign-in.

Agent prompt: Keep the page bytes fixed and restore the previous membership list. Which request detects the stale permission? Show why checking only the current reviewer's response misses it.
