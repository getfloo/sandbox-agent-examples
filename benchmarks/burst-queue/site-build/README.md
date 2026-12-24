# How long until all ten agent builds return the right page?

Run a clean build, edit a small input file and rebuild in each of ten workspaces. Time the first verified page and the last correct rebuild. A successful process that serves the old HTML fails the check.

## Run on a laptop

Use Git and Python 3.10 or later in a fresh directory. No SDK, account, package download or network call is needed after cloning.

```bash
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples/benchmarks/burst-queue/site-build
python3 probe.py --bundle pages --save run.json
python3 probe.py --check pages
python3 -m unittest -v test_probe
```

Expect ten initial and ten edited results, empty `missing` and `cleanup_unconfirmed` lists, `PASS 10/10 edited pages` and 11 passing tests. Use fresh output names for a second run. The [driver](probe.py) refuses to overwrite an existing file or bundle directory.

For a wait between builds, run this in the same folder.

```bash
python3 probe.py --gap 8 --bundle after-wait --save wait.json
python3 probe.py --check after-wait
```

The gap runs concurrently across tasks. A local wait cannot demonstrate VM detachment or billing.

## What if only four builds can run at once?

Run from this directory with Python 3.10 or later. [bounded.py](bounded.py) stages all ten inputs on local disk, then runs the same Python builds in waves. It simulates admission before the first command. Each admitted job holds its slot through both revisions and cleanup. The next wave waits for every close in the previous wave.

```bash
python3 bounded.py --save queued.json
python3 -m unittest -v test_bounded test_probe
```

Expect 18 tests and 11 requests for ten jobs. Task 7 receives one explicit refusal before any command runs. The dispatcher retries that ID once in the next wave using its original workspace.

| Wave | Runs | Refused |
|---|---|---|
| 1 | 1, 2, 3, 4 | None |
| 2 | 5, 6, 8 | 7 |
| 3 | 9, 10, 7 | None |

Run `python3 bounded.py --no-retry --save partial.json` separately. Expect exit 1, ten requests, nine correct pages, `missing: [7]`, `all_verified_ns: null` and no unconfirmed closes. No command ran for task 7. An uncertain command reply never triggers this retry. A failed close blocks further waves and the driver attempts to close every remaining workspace.

- Start the caller clock before staging. Queue time runs from all inputs ready to each accepted admission, including the wait after a refusal. The queue sample excludes jobs that never enter, so report the missing IDs beside it.
- `edited` times include staging, queueing, both builds and byte checks. `last_close_ns` includes cleanup attempts. Check `cleanup_unconfirmed` before treating a slot as free.
- Compare the same edited page hashes to `run.json` by task ID. The one-shot driver creates workspaces concurrently. This one stages files serially, uses fixed waves and injects a refusal. The timing difference includes all three changes.

This runs local subprocesses. It does not allocate CPU or memory quotas, measure a hosted queue or establish provider billing. For a hosted comparison, record [requested and allocated sizes](https://getfloo.com/docs/guides/sandbox-limits#can-ten-builds-run-at-once), VM attachment and actual release separately.

## Should a slow build block the next batch?

From this directory, run the first command above to create `pages/` if needed. Then run the [dispatch model](dispatch.py).

```bash
python3 dispatch.py pages --save dispatch.json
python3 -m unittest -v test_dispatch
```

Expect eight passing tests. A stale page stops the model. The driver checks the actual local pages, then assigns synthetic service times to their task IDs. It ignores laptop timings and uses no provider. This comparison has no refusals or retries.

All ten jobs arrive at second zero in ID order. Four slots are free. Task 1 needs eight seconds to return the correct page. The other nine need two seconds each. Hold a slot for one extra second after verification to model cleanup. A wave waits for every slot in the batch to close. Rolling dispatch admits the next job into each released slot.

| Model, seconds | Last correct page | Last confirmed release | Wait for tasks 9 and 10 |
|---|---:|---:|---|
| Waves | 14 | 15 | 12, 12 |
| Rolling | 8 | 9 | 6, 6 |
| Rolling with alternating customers | 8 | 9 | 0, 0 |
| Waves with one start per second | 18 | 19 | 15, 16 |
| Rolling with one start per second | 11 | 12 | 8, 9 |
| Slow task last, waves or rolling | 14 | 15 | 6, 6 |
| Rolling with task 2 release unconfirmed | 11 | Unknown | 9, 9 |

- Inspect `rows` in the JSON for each job’s wait, verification and release. Every fully released schedule uses 36 occupied slot-seconds. A shorter deadline does not imply lower charges.
- Customer A owns tasks 1 through 8. Customer B owns 9 and 10. Alternating takes one job per customer per turn, starting with 1, 9, 2, 10. Task 3 waits three seconds instead of zero. This is an app scheduling choice.
- The paced cases impose a one-second minimum gap between starts. Check whether your provider limits [creation requests](https://docs.e2b.dev/billing) or [allocated vCPUs](https://vercel.com/docs/sandbox/pricing). A file edit in an existing workspace need not create another sandbox.
- With a lost close, keep that slot unavailable and use the other three. The ten results can still be valid while total occupancy remains unknown.

## Check the work

Each workspace receives [build.py](build.py) and a task-specific input. It builds a static table of 1,001 shipping prices. The edit moves the free-shipping threshold from 5,001 to 5,000 cents. For a $50 order, shipping changes from 599 cents to zero. Both commands print the same line for the same task.

The caller checks exit code, stdout, task identity and every byte of each page against a separate reference. It rereads the original input before writing the edit. A stale page, swapped ID or changed input fails the attempt. The bundle contains the verified bytes fetched from the workspaces. It is written only after all ten results pass and all ten close calls return successfully.

| SHA-256, UTF-8 with LF | Value |
|---|---|
| build.py | `2a75012f82469a34d2e272600eb7bd8736c1d3479980dcde92c09cbae0b67637` |
| pages/task-7.html | `8c5b3ec09458cb79b6ca2c010d67d34b06b26b8e32a345745697d91315eede8b` |

Run `python3 -m unittest -v test_probe.TestBuild.test_incomplete_batch_withholds_bundle` to inject a stale task 7. The [test suite](test_probe.py) also covers admission failure, cleanup failure, duplicate IDs and invalid clocks.

## Read the timing file

One monotonic clock starts when ten client threads reach a barrier. Each task gets one attempt. All nanoseconds in the rows are offsets from this common start.

| Field | Endpoint |
|---|---|
| `dispatch_ns`, `created_ns` | Client dispatch and workspace handle returned |
| `first_valid_ns` | Initial source transferred, build completed, page returned and verified |
| `edit_start_ns`, `edit_end_ns` | Start of the source read and end of the edited file write |
| `verified_ns` | Edited page returned and verified |
| `finished_ns` | End of the attempt including cleanup |

The summary’s `initial.first_ns` is time to the first correct original page. `edited.first_ns` is time to the first correct revision. Each distribution uses its own successful sample count. With ten successes the nearest-rank p95 is the maximum. `all_verified_ns` is null if any edited result is missing. Keep cleanup failures separate even when all pages pass. An exception before the factory returns leaves cleanup unconfirmed.

[AIMultiple](https://aimultiple.com/ai-agent-sandbox) clocks creation through one echo for startup. Its build downloads Node.js and marked, installs dependencies, builds and runs tests. This smaller Python probe includes caller-side transfer and verification. Do not place its timings in either table.

## Run the same driver with a different workspace

Only the local adapter is included. For a separately authorized evaluation, import `probe.run(factory, label="provider-config", gap=8)` from this directory. The callable receives an integer task ID and returns one new handle per call. Implement these four synchronous methods in your adapter.

| Method | Contract |
|---|---|
| `write(name, data)` | Write exact bytes under the job’s workspace. Use the provider file API, including for the edit. |
| `read(name)` | Return bytes from that same workspace. Cap input and output reads at 128 KiB for this fixture. |
| `build()` | Run `python3 -I build.py` there with a 15-second command deadline. Return `(exit_code, stdout_bytes)`. |
| `close()` | End the workspace and verify release. Raise on unconfirmed cleanup. |

The factory owns cleanup if creation fails before it returns a handle. Bound every API call and set a provider lifetime longer than the two command deadlines, setup, edit, gap and cleanup. Preserve failed attempts. Do not log credentials or include private identifiers in shared results. The local CLI exits nonzero on a missing result or unconfirmed cleanup. An adapter caller must check both lists in the returned dictionary.

- Pin the commit, Python, SDK, region, image, input and concurrency. Record requested and allocated resources separately. On [Floo](https://getfloo.com/docs/guides/sandbox-limits#does-a-2-vcpu-sandbox-with-4-gib-count-as-two-slots) a request for 2 vCPUs and 4 GiB needs a large VM. Ten at once require 40 available sandbox vCPUs. Queue time belongs in the result if only four fit.
- Separate clean, warm and resumed trials. Record attachment before and after the file edit out of band when possible. A diagnostic command can itself wake the machine. Use unknown when a provider cannot expose a state.
- Keep the initial and edited outputs, attempt counts and elapsed clocks separate from usage. Include preparation, storage, retries, idle time and teardown before dividing settled charges by the count of correct builds. Report missing cost as unknown.
- To verify a deployed copy, retrieve the ten static pages without rewriting them. Save each as `task-N.html` for N from 1 to 10 and run `python3 probe.py --check downloaded` against that folder. A pass verifies those files only. Check the customer-facing URL, permissions and release separately.

> Agent prompt: Run the local commands and the stale task test. Identify the first valid build, the last valid edited page and whether every workspace closed. Explain why an old page with a successful exit cannot count.
