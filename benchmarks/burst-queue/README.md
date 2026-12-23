# What will 100 short agent jobs cost if some fail?

Budget one small Floo VM per test attempt. Reserve capacity for other attached machines, including any Lite workers that call a remote model. The app queues excess work. The model provider runs inference.

## Run offline

Use Git and Python 3.10 or later. These commands simulate a queue in memory. They start no VMs.

```sh
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
python3 benchmarks/burst-queue/plan.py
python3 benchmarks/burst-queue/plan.py --reserved 16 --warm 5 --fail-first 1
python3 benchmarks/burst-queue/plan.py --fail-first 20 --no-retry
python3 benchmarks/burst-queue/plan.py --jobs 1000 --seconds 120 --limit 1 --warm 5 --fail-first 20
python3 -m unittest discover -s benchmarks/burst-queue
```

| Scenario | Attempts | Successes | Last result | Last slot released | Test VM credits | Credits per success |
|---|---:|---:|---:|---:|---:|---:|
| 64 slots, five minutes each | 100 | 100 | 600 s | 600 s | 0.4375 | 0.004375 |
| 48 free, 5 s warm, one retry | 101 | 100 | 910 s | 915 s | 0.444505208 | 0.004445052083 |
| 20 fail, no retries | 100 | 80 | 600 s | 600 s | 0.4375 | 0.00546875 |
| 1 slot, two minutes each, 5 s warm, 20 retries | 1,020 | 1,000 | 127,495 s | 127,500 s | 1.8115625 | 0.0018115625 |

If the 100 jobs must all finish within five minutes, 64 slots cannot meet that deadline. Check [Floo plan limits](https://getfloo.com/docs/guides/sandbox-limits) and available capacity before choosing a batch size. Even a limit of 100 does not guarantee immediate starts.

## Change the assumptions

The queue starts full. Each attempt uses 512 MiB and one slot until release. Set `--limit` to the org vCPU limit and `--reserved` to other attached vCPUs. Both stay fixed for this simulation. Failed attempts run their full duration. A retry goes to the back of the queue after its predecessor releases the slot. Every retry succeeds in this fixture. If nothing succeeds, the unit cost is null.

The [Floo pricing schedule](https://getfloo.com/pricing#pricing-schedule) uses credits per hour. For every attempt, multiply active seconds by `0.045 × max(0.25, cpu) + 0.015 × 0.5`. Add warm seconds times `0.045 × 0.25 + 0.015 × 0.5`. Divide by 3,600. The default is one full vCPU during the command. Try `--cpu 0.25` for the floor.

Include startup in the active duration if you have measured it. The defaults assume zero startup and no warm tail. Add worker charges, storage, model calls and monthly plan costs separately. Compare against settled usage before using the estimates in a quote. This example measures no provider latency or cost.

## Agent prompt

> Run the four scenarios. Hold the workload fixed and change the reserved vCPUs from 0 to 16. Show the queue delay, test VM credits and failed attempts separately. Use no credentials.

## Is a shorter warm window cheaper between tests?

Run these commands from the checkout root. Compare two full-CPU tests of 30 seconds each with a 60-second gap. A small VM uses 0.0525 credits per full-CPU hour and 0.01875 per idle hour at the [published floor](https://getfloo.com/docs/guides/sandboxes#pricing).

```sh
python3 benchmarks/burst-queue/gap.py
python3 benchmarks/burst-queue/gap.py --extra 20
python3 benchmarks/burst-queue/gap.py --short-passes 82
python3 benchmarks/burst-queue/gap.py --worker 0.00022
python3 -m unittest discover -s benchmarks/burst-queue
```

One policy stays attached through the gap. The other stays warm for five seconds and detaches. With five extra full-CPU seconds after detachment and all 100 attempts passing, the short window costs 0.000973958333 modeled credits per pass. Staying attached costs 0.0011875.

| Change one assumption | Lower modeled cost per pass |
|---|---|
| Add 20 full-CPU seconds instead of five | Stay attached |
| Only 82 of 100 short-window attempts pass | Stay attached |
| Add 0.00022 worker credits per detached attempt | Stay attached |

Use `--gap` and `--warm` for durations in seconds. Set `--extra` to additional billed full-CPU seconds, such as rebuilding state. Elapsed restart latency can differ from billed compute. If the gap ends while warm, the model adds no restart work. Set `--worker` only for incremental worker credits during recovery. The default is zero.

Each attempt runs both tests, including failures, and terminates immediately after the second test. `--kept-passes` and `--short-passes` count successful outcomes in 100 attempts each. The calculator withholds a comparison if either has no successes. Include common worker charges, model calls, storage and plan costs in a full budget, especially when pass counts differ. All timings and success rates here are synthetic. A job that needs live process state must first pass a continuity test.

## Which paid Floo plan covers a four-hour batch?

Choose paid Pro in this model. All 1,000 small jobs arrive together. Each attempt takes 120 full-CPU seconds plus five warm seconds before slot release. Twenty fail on the first attempt and pass on a single retry. The app accepts a job's result as soon as its command finishes.

Run the [deadline calculator](deadline.py) from the checkout root.

```sh
python3 benchmarks/burst-queue/deadline.py
python3 benchmarks/burst-queue/deadline.py --deadline 129600
python3 benchmarks/burst-queue/deadline.py --reserved 8
python3 benchmarks/burst-queue/deadline.py --jobs 100 --seconds 300 --fail-first 0 --deadline 600
python3 -m unittest discover -s benchmarks/burst-queue -p test_deadline.py -v
```

Expect `Pro`, `Starter`, `Team` and `null` for `lowest_covered_plan`, then five passing tests.

| Default workload | Monthly plan | Included credits | Small slots | Final result |
|---|---:|---:|---:|---:|
| Starter | $4 | 4 | 1 | 35 h 24 min 55 s |
| Paid Pro | $25 | 25 | 16 | 2 h 13 min 15 s |
| Team | $250 | 250 | 64 | 33 min 15 s |

All three use 1.8115625 modeled test VM credits. The plan floor and available slots differ. With eight vCPUs reserved for other work, Pro needs 4 h 26 min 35 s. The last example queues 100 five-minute jobs. Even Team takes 605 seconds with the five-second warm tail. No listed plan meets that ten-minute deadline.

The [Floo schedule](https://getfloo.com/pricing) supplies subscription prices, credits and limits. The calculator assumes one builder, one app, unused monthly credits and small 512 MiB machines. It compares recurring paid plans with enough included credits and a timely last result. It excludes trials, custom contracts and additional credit purchases. Use whole seconds. Keep each attempt within an hour including warm time.

The model assumes immediate starts and a full vCPU during execution. Use measured durations and include setup before making a capacity commitment. It reserves slots without billing for other workers. Deduct other usage from available credits and budget separately for workers, storage and remote inference. No model or VM runs here.

> Agent prompt: vary the deadline while holding the test work fixed. Show when Pro stops fitting and why the test VM credits stay constant.
