# Benchmark artifacts

The local events file is the raw output of a real execution of the credential-free fixture. Its timing is not provider performance.

Each future hosted result should ship in a separate dated directory containing:

- A manifest with harness commit, provider and SDK version, plan, region, resources, image or template revision, lifecycle policy, trial order, and exact reproduction command.
- Raw timestamped events for all trials, including failures, patch verification, plus identified provisioning and cleanup boundaries.
- Redacted billing evidence with per-trial or isolated-window attribution, currency, rate date, and separate compute, idle, storage and other charges. State what was measured, estimated, or unavailable.
- A derived summary and the command that regenerates it. Cost per verified run is total attributable spend, including failures, divided by verified successes. With zero successes it is undefined; with missing billing data it is unmeasured.

Do not publish organization identifiers, credentials, customer data or arbitrary provider payloads. Keep the unredacted source private if needed and describe redactions so the totals remain auditable.
