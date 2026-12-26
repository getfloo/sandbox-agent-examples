# Check a workload before choosing a sandbox

These checks run on synthetic data locally. Run from the root of this repository. No provider credentials or network access inside the jobs are needed. Installing dependencies can download packages.

## Which duplicate did the Excel report keep?

With [uv](https://docs.astral.sh/uv/), run the following command.

```bash
uv run --no-project --python 3.12 --with openpyxl==3.1.5 python -I benchmarks/workload-fit/excel.py
```

Expect three tests. The [caller](excel.py) creates two real Excel files with one currency, text IDs and integer cents. A child process writes exceptions.xlsx. The caller reads the bytes after exit, checks every output row and verifies the receipt again after removing the working directory.

| ID | Decision | Output rows |
|---|---|---:|
| 001 | Match | 0 |
| A | Two left rows, one right. Equal sums still need review. | 3 |
| B | Different cents | 2 |
| C | Missing on right | 1 |
| D | Missing on left | 1 |
| Z | One left row, two identical right rows | 3 |

The example rejects formulas, errors and invalid field types. It assumes small trusted files. It does not evaluate formulas, clean untrusted archives or choose which duplicate to pay. A trusted caller records owner and SHA-256 of both inputs and the exact exported bytes. Changing both matching amounts leaves the exceptions unchanged but invalidates that record. Store approval separately and check the current caller's permission before download.

### How does the caller get the workbook after cleanup?

Use the same [Excel worker](excel.py) with the [Floo SDK caller](excel_caller.py). Run these commands in a fresh checkout with uv.

```bash
uv run --no-project --python 3.12 --with openpyxl==3.1.5 --with XlsxWriter==3.3.7 --with floo-sandbox==0.7.0 python -B benchmarks/workload-fit/check_excel_caller.py
uv run --no-project --python 3.12 --with openpyxl==3.1.5 --with XlsxWriter==3.3.7 --with floo-sandbox==0.7.0 python -B benchmarks/workload-fit/check_excel_caller.py --sample
```

Expect seven tests and a new `exceptions.xlsx` in the current directory. The sample refuses to overwrite a file. It uses XlsxWriter for both inputs and reopens all ten output rows after removing the job directory. The [tests](check_excel_caller.py) also check that two left rows and three right rows with the same ID return five source rows.

The replay uses the published SDK filesystem methods with a local session. It checks the command signature and runs the worker in a local subprocess. It does not start a hosted machine or test network isolation.

For a hosted job, pass `collect(sb, left, right)` a fresh Agent Computer with Python and openpyxl installed and two trusted workbook byte strings. Request `block_network=True` at creation. The caller owns cleanup and must end the Agent Computer in a `finally` block. Hosted runs use credits.

The helper caps each input and the output at 2 MiB. It checks the exit code before reading the result, compares the byte count with the reported size and verifies the sheet and headers. Keep the returned bytes outside the Agent Computer. These checks assume a trusted worker and small files. They do not authenticate the report or limit the size of expanded archives.

## Can a user reopen a measured result after the sandbox is gone?

With Git and uv on Linux or macOS, run the [order check](profile_tool.py) from the repository root.

```bash
uv run --no-project --python 3.12 benchmarks/workload-fit/profile_tool.py
```

Expect four tests. The SDK sends requests to a simulated transport. A real local child holds 24 MiB of scratch space, waits three seconds, adds 13 and 29 and prints 42. The launcher uses [wait4](https://docs.python.org/3/library/os.html#os.wait4) to return CPU seconds (user plus system), elapsed seconds and peak resident KiB for that child. The sample includes interpreter overhead. It cannot size the whole VM or tell you how many seconds Floo billed.

The app records the owner, job and input digest in SQLite before dispatch. After cleanup it reopens the result from a fresh database connection. Reopening runs no second command. Another owner and a changed input with the same total both fail. A bad total or nonzero command exit leaves the claim unresolved. Reconcile that attempt before retrying. The test removes its temporary database on exit.

For a real app, use the authenticated caller as owner and keep this record outside the Agent Computer. The example trusts its own program. Never use measurements supplied by customer code for billing. The `measure` function requests one 1-vCPU, 512 MiB machine and termination in a finally block. Calling it with a real Floo app uses credits. The tests use the Python 0.7.0 SDK with simulated service replies and no account.

[Modeled idle cost](https://getfloo.com/docs/guides/sandbox-sizes#pricing) for 1,000 separate 30-minute waits on that size at its CPU floor:

| State during the gap | Attached seconds per job | VM compute credits for the batch |
|---|---:|---:|
| Keep running | 1,800 | 9.375000 |
| Sleep after five warm seconds | 5 | 0.026042 |
| Already terminated | 0 | 0 |

The rate is `0.25 × 0.045 + 0.5 × 0.015 = 0.01875` credits per attached hour. Assume no active processes or other requests during the gap. The model excludes the command, boot, termination, file storage, app, worker, database, model calls, plan fees and included credits. The example does not wait 30 minutes or start 1,000 machines.

Agent prompt: Run the local check. Explain which result survives deletion of the job directory and why child CPU time cannot reconstruct the bill.

## What did a three-second command consume?

Use Docker with a local Linux engine and the pinned Python 3.12 Bookworm image. If absent, fetch the image once with Docker. The test uses a disposable container with no network and a temporary filesystem. It never modifies host settings.

```bash
docker pull python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3
```

```bash
docker run --rm --pull=never --network none --read-only --user 65534:65534 --tmpfs /tmp:rw,exec,size=128m,mode=1777 -i python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3 python -IB - < benchmarks/workload-fit/linux.py
```

The [Linux checks](linux.py) exercise seven cases.

1. A small C launcher calls [wait4](https://man7.org/linux/man-pages/man2/wait4.2.html) for each single-process test. A touches 4 MiB and sleeps. B touches 48 MiB and computes for three seconds. Both return 42. Read the measured user and system seconds and peak resident KiB. A synthetic score improvement from 91 to 92 fails a 32 MiB budget. Exact peaks vary. These numbers exclude the rest of the VM.
2. A separate calculation models 1,000 attached 120-second jobs with 512 MiB and a 0.25 vCPU floor. At [Floo rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing) of 0.045 credits per vCPU-hour and 0.015 per GiB-hour, constant 25% uses 0.625 credits. Thirty full seconds followed by 90 idle seconds use 0.90625 if the floor applies in each second. This model excludes extra time, retries, worker, storage, transfers and plan minimums. It does not read usage records.
3. Ten temporary directories start with copies of one compiled library. Replacing one leaves the original and nine copies unchanged. Editing source without rebuilding still returns 42. Recompiling changes the executable digest and returns 43. All directories share a local user, so this tests file selection only.
4. Two copies of one synthetic executable each report glibc 2.36 from inside the running process and deliberately call abort with an empty environment. This tests capture, not a bug in glibc. It sets its own soft core limit within the hard limit. The test requires a plain local core filename with no PID suffix and checks those conditions before running the program. It copies the core, source, executable and separate symbols into a separate temporary directory and removes the job. It checks all four digests, the GNU build-ID notes, ELF type and process notes. The trusted fixture also reports the paths of its loaded libc and dynamic loader before aborting. The test copies both from the read-only image under a temporary sysroot, verifies digests and build IDs, rejects a missing or substituted libc and verifies the restored file. It removes the report. It does not run a debugger or exercise a hosted image. If the host routes cores elsewhere, skip this case by appending `Workload.test_short_job Workload.test_native Workload.test_billing_model` after the command's `python -IB -` and before redirection. Leave host settings alone.
5. A second build has the same filenames but different code. Reject that pair and a mix of the first executable and the second symbol file. Appending bytes leaves the original build ID intact but fails the digest check. Keep the original receipt outside the build directory.
6. Each child holds 24 MiB of private pages until sampled. With one child at a time the sample fits a 36 MiB allowance. With two active, the sum of proportional set size (PSS) samples exceeds the allowance, even though each individual peak RSS sample fits. This sample excludes the launcher and other processes and is not a VM high-water mark.
7. The retry control starts a fresh process for each attempt. Both sleep for three seconds. The first touches 48 MiB and deliberately exits 7. The second touches 4 MiB and exits 0. The controller keeps both measurements, rejects a failed or unrelated sample for the accepted result and matches the successful attempt by ID. No memory limit is exceeded. This checks attribution only.

Run selected checks with Bash and the same cached image on a local Docker engine using a Unix socket:

```bash
bash benchmarks/workload-fit/run-linux.sh memory
bash benchmarks/workload-fit/run-linux.sh symbols
bash benchmarks/workload-fit/run-linux.sh core
```

The core check runs in two fresh directories. The pinned image's `file -b core` reports a short synthetic attempt ID passed on the command line. A valid dump from attempt 01 fails the attempt 02 check even with its own correct digest. The test verifies attempt 02 again after removing the job, rejects appended bytes and checks the restored file. Use a trusted external record of the attempt and digest. Arguments can be truncated or controlled by the process, so treat the marker as a diagnostic only. Keep private values out of arguments and real dumps out of public artifacts.

The memory check requires readable `/proc/PID/smaps_rollup` for the fixture children. The symbols check needs no crash. The core check includes the symbols test and requires a compatible core filename as above.

Expect seven passes for the full suite on a compatible Linux engine. An unavailable core is a failed prerequisite for the crash check. No hosted image, CPU accounting, Android emulator or provider dump policy is tested. Use synthetic processes only. Real core files can contain credentials and private data.

Agent prompt: Run the local checks. Explain which rows need a human decision, which binary ran, and why a process peak cannot set the entire VM size.

## Should every test start with 2 GiB?

Run the [VM compute model](retry_cost.py) locally with Python 3.12. It uses no provider account.

```bash
python3 benchmarks/workload-fit/retry_cost.py --test
python3 benchmarks/workload-fit/retry_cost.py --jobs 1000 --retries 200
python3 benchmarks/workload-fit/retry_cost.py --jobs 1000 --retries 500
python3 benchmarks/workload-fit/retry_cost.py --jobs 1000 --retries 500 --failed 1
```

Each job succeeds on 2 GiB in three seconds. Some also fit 512 MiB and finish in the same time. The rest need one retry on 2 GiB if started small. Give each attempt a fresh 1-vCPU VM, one full CPU while active and five attached idle seconds at the 0.25 vCPU floor. Change those durations with `--success`, `--failed` and `--warm`. Memory is configured for the whole interval. Use [Floo's published rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing) of 0.045 credits per vCPU-hour and 0.015 per GiB-hour.

At 200 retries, starting small costs 0.09375 VM credits. At 500 retries it costs 0.1296875. Always using 2 GiB costs 0.11979167 in both cases. If failed attempts end after one busy second, 500 retries cost 0.11510417. The known-size policy assumes perfect, free input classification. This is an illustrative model with 1,000 accepted outputs. It excludes startup, other attached time, worker usage, storage, transfers, model calls and plan fees. It uses no Linux test results or production measurements.
