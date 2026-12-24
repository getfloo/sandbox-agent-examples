# Does a five-minute health check keep a preview in memory?

A coding agent has finished a build. The reviewer goes away for an hour. Compare leaving the preview alone with a monitor that opens a fresh connection every 15 or 5 minutes.

Run from the repository root with Python 3.10 or later. Only the standard library is required.

```bash
cd benchmarks/intermittent-edit/polling
python3 polling.py
python3 -m unittest -v test_polling
```

```text
Local HTTP, modeled hour. Excludes storage and plan costs.
interval_s  probes  RAM_s  disk_s  vCPU_s  compute_credits
         0       0    600    3000       0      0.001250000
       900       3   2400    1200    0.75      0.005009375
       300      11   3600       0    2.75      0.007534375
```

The loopback server stays up during the replay. Each real HTTP check must return 200 and the marker `review-8`. A stale page fails the run. The simulated clock advances without sleeping. No hosted tunnel opens and the script measures no wake time or billed usage.

## Read the model

- Start just after a successful request at second 0. Its CPU belongs to the preceding work. End immediately before second 3600. At five-minute intervals the first poll is at 300 and the last at 3300.
- Use a persistent 512 MiB Agent Computer with [standby enabled](https://getfloo.com/docs/guides/sandbox-lifetime#keep-processes-across-idle-time). It has a quiet listener, no other traffic and no open connections between checks. Each new successful connection refreshes the assumed 600-second RAM window. Count overlapping seconds once. Count the rest as paused to disk. This idealizes the timing of idle checks and assumes no early pause or failed resume.
- [Published rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing) give `(RAM_s × 0.5 × 0.015 + vCPU_s × 0.045) / 3600` compute credits. Assume 0.25 billable vCPU-seconds per poll including any wake work. This is a sensitivity input, not a per-request charge. Real CPU, retries and memory transitions can differ. At five minutes the RAM component alone is 0.0075 credits.
- Price paused memory and workspace files separately at the [Storage rate](https://getfloo.com/pricing). The model excludes other work and plan fees. Check [plan and lifetime limits](https://getfloo.com/docs/guides/sandbox-lifetime#set-the-lifetime) before choosing persistent mode.
- A regular Agent Computer running a background server remains attached even without polling. After detachment, a [preview request](https://getfloo.com/docs/guides/sandbox-network#open-a-port-to-the-internet) cannot restart that server.

## Try a different schedule

From this directory run `python3 polling.py --interval 900 --standby 1200 --vcpu-seconds 2`. The longer standby assumption covers the full hour. Three polls use six modeled vCPU-seconds. Expect 0.007575000 compute credits.

Agent prompt: Keep the same build and interval. Compare 600 and 1200 seconds of standby. Explain which memory windows overlap, then list the inputs you would replace with [billing records](https://getfloo.com/docs/cli/billing#sandboxes) before using the estimate.
