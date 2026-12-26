# Can my agent read one report without receiving the API key?

Run from the repository root with uv. Setup may download Python and the pinned package. The test uses synthetic values and makes no service calls.

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/report-access/check.py
```

Expect 15 passing tests and two audit events.

```json
{"decision": "allow", "job": "job-7", "policy": "report.read"}
{"decision": "deny", "job": "job-7", "policy": "report.read"}
```

Choose between these two designs.

- **Access to a trusted host.** Configure the secret's `allowed_hosts` on the app. The [Floo network guide](https://getfloo.com/docs/guides/sandbox-network#send-a-secret) explains how the guest uses a placeholder. Two client tests intercept SDK 0.7.0 before HTTP. They check that `Secret.from_name` sends a reference and the separate network option limits the destination. `Secret.from_dict` puts a literal value in the guest environment. The mock cannot verify hosted enforcement.
- **Access to one report.** Keep the credential in your app. The guest only requests a read of R7. The app selects its own API client and approves the job against a current grant. Thirteen tests cover the 200-cent response, six requests denied before any upstream call, a mismatched response owner and a timeout. A request to update R7 fails even though the read uses the same service.

A queued request holds a reference to the original grant revision. Load that revision on the server. Check it against the current grant before the read and before returning the result. An old request after renewal makes zero upstream calls. Revocation, expiry and renewal during the read each produce one upstream call and zero deliveries. A later revocation cannot recall bytes already delivered.

Only the request comes from the guest. The example supplies a trusted principal, job grant, clock and in-memory client. In your app, authenticate the caller, bind the job to that identity, load the current grant on each request and store audit records durably. Never pass the upstream credential to the guest in this design. The audit records the policy that ran without copying request fields or response data.

Agent prompt: Explain what restricts the hostname and what prevents a second operation on it. Verify the rejected update never reaches the mock client.
