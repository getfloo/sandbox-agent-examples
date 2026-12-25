# What do 1,000 short Python repairs cost?

The local check runs two Python processes in one temporary workspace. It requires the shipping test to fail at exactly $50, applies the [expected edit](fixture/expected.diff) and checks all three prices. It runs once without waiting. The model assigns time and memory independently of that check.

## Run locally

Use Git and Python 3.10 or later. The optional size check uses uv and downloads the pinned package. No provider account or model key is needed.

```bash
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
python3 benchmarks/intermittent-edit/two_bursts.py
python3 -m unittest discover -s benchmarks/intermittent-edit -p test_two_bursts.py -v
python3 benchmarks/intermittent-edit/two_bursts.py --worker-gap 17
uv run --isolated --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/intermittent-edit/check_size.py
```

Expect `Local: expected failure, exact patch, 3 cases passed`, seven passing tests and a tie at 17 seconds in the worker calculation.

## Same input, different meters

[Fly’s code interpreter comparison](https://fly.io/learn/code-interpreter-pricing/) models 1,000 executions with ten CPU seconds in one minute. Here each execution is two five-second runs at one vCPU with a 50-second gap. A controller outside the sandbox closes the first command and all connections, waits for a remote model and edits the file at the second burst. End the sandbox immediately after that test. Use the same workspace throughout. No process needs to survive the gap.

Assume the workload fits 512 MiB and a Sprite meters 0.3 GB of actual memory while awake. The following figures use published rates checked December 24, 2026. Multiply each expression by 1,000. Divide the batch by 1,000 for usage per verified repair. All 1,000 attempts succeed in the model.

| Configuration | Per repair | Batch |
|---|---|---:|
| Floo small, default warm window | `(10 × 0.0525 + 5 × 0.01875) / 3600` | 0.171875 credits |
| Floo small, zero warm seconds | `10 × 0.0525 / 3600` | 0.145833 credits |
| Fly Sprite, default 30-second idle timer | `(10 × 0.0385 + 40 × 0.3 × 0.021875) / 3600` | $0.179861 |
| Fly Sprite, 10-second idle timer | `(10 × 0.0385 + 20 × 0.3 × 0.021875) / 3600` | $0.143403 |
| Vercel Sandbox Pro, iad1, one creation | `(10 × 0.128 + 60 × 2 × 0.0212) / 3600 + 0.60 / 1000000` | $1.062822 |

- [Floo](https://getfloo.com/pricing#pricing-schedule) bills 0.045 credits per vCPU-hour and 0.015 per GiB-hour. [A small VM](https://getfloo.com/docs/guides/sandbox-sizes#pricing) holds 0.25 vCPU and 0.5 GiB while warm. The file survives detachment. Subscription overage is $1 per credit. Starter costs $4/month with four credits and one small VM at a time. With unused credits the timer change can leave the bill unchanged.
- [Fly](https://fly.io/sprites/) meters CPU and memory used. An [open session or connection](https://docs.fly.io/sprites/concepts/lifecycle) can prevent sleep. Adjust awake time if that happens. Hot and cold storage cost extra. For example, 2 GB of hot storage held for 40 seconds on each of 1,000 runs adds `2 × 40 × 1000 × 0.000683 / 3600` or $0.015178 before any cold storage.
- [Vercel](https://vercel.com/docs/sandbox/pricing) meters active CPU and provisioned memory with a one-minute memory minimum. Select one vCPU with 2 GB. Keep one sandbox for both commands. The calculation includes one creation per repair.

These are compute and creation estimates. Exclude storage, transfer, plan fees, credits included with a plan, external orchestration and inference. Assume zero extra setup, wake and teardown time. One extra full-CPU second per repair on Floo adds 0.014583 credits per batch, more than the default compute difference at $1 per credit. For a hosted comparison, meter every transition and failed attempt, check the exact patch and divide by verified repairs. Report zero successes separately.

## Should the loop run inside the test VM?

The second model moves the controller onto Floo. Both options spend two additional full CPU seconds in the gap calling the model and applying the patch. Inference stays remote. Use `--worker-gap` to change only this model and `--jobs` for the batch size.

- One small VM stays attached. It runs for 12 busy seconds and spends the rest of the gap at the CPU floor.
- [Lite](https://getfloo.com/docs/guides/coding-agent-sandbox-setup#where-should-a-model-calling-agent-run-its-tests) runs for two busy seconds. Its 512 MiB stays on RAM standby through both tests and the remainder of the wait. The child bills ten busy seconds plus up to five warm seconds. Allow capacity for both.

At a 50-second gap the combined VM uses 0.425000 credits. Lite adds 0.150000 to the child’s 0.171875 for 0.321875 credits. At 17 seconds both use 0.253125 credits. This threshold changes with memory, CPU, warm time and startup overhead.

## What happens to a 2-vCPU, 4-GiB request?

A request for two vCPUs and 4,096 MiB fits two vCPUs. At 4,097 MiB it takes four vCPUs and 8 GiB. [Check the current sizes](https://getfloo.com/docs/guides/sandbox-sizes#size-a-sandbox) before setting the batch width.

Run from the repository root with four vCPUs already attached on [paid Pro](https://getfloo.com/docs/guides/sandbox-limits#vcpus-at-once-by-plan). The trial has a different limit.

```bash
uv run --isolated --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/intermittent-edit/check_size.py --jobs 10 --used 4
```

| Requested MiB per job | Fitted size | Fit now | Leave queued |
|---|---|---|---|
| 4,096 | 2 vCPUs, 4 GiB | 6 | 4 |
| 4,097 | 4 vCPUs, 8 GiB | 3 | 7 |

[The check](check_size.py) uses version-specific helpers from [floo-sandbox 0.7.0](https://pypi.org/project/floo-sandbox/0.7.0/). Add `--memory 16385` to see an oversized request fail locally with exit code 2. In a separate run, change `--used 4` to `--used 15` to leave all ten jobs queued.

The model assumes one attached VM per job, an unchanged 16-vCPU cap and no other arrivals. At 4,096 MiB, an attached VM costs an estimated 0.0825 credits per idle hour or 0.15 credits per hour using two vCPUs at the [published rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing). This excludes storage, transfer and plan fees. The script makes no reservation and measures no startup time. Check [capacity errors](https://getfloo.com/docs/guides/sandbox-limits#what-happens-at-the-limit) when the first command needs a VM.

> Agent prompt: Run the checks. Explain why changing the idle timers reverses the compute comparison and which charges still need a real bill. Check the worker result at 16, 17 and 18 seconds.
