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

## What did a three-second command consume?

Use Docker with a local Linux engine and the pinned Python 3.12 Bookworm image. If absent, fetch the image once with Docker. The test uses a disposable container with no network and a temporary filesystem. It never modifies host settings.

```bash
docker pull python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3
```

```bash
docker run --rm --pull=never --network none --read-only --user 65534:65534 --tmpfs /tmp:rw,exec,size=128m,mode=1777 -i python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3 python -IB - < benchmarks/workload-fit/linux.py
```

The [Linux checks](linux.py) exercise four cases.

1. A small C launcher calls [wait4](https://man7.org/linux/man-pages/man2/wait4.2.html) for each single-process test. A touches 4 MiB and sleeps. B touches 48 MiB and computes for three seconds. Both return 42. Read the measured user and system seconds and peak resident KiB. A synthetic score improvement from 91 to 92 fails a 32 MiB budget. Exact peaks vary. These numbers exclude the rest of the VM.
2. A separate calculation models 1,000 attached 120-second jobs with 512 MiB and a 0.25 vCPU floor. At [Floo rates](https://getfloo.com/docs/guides/sandbox-sizes#pricing) of 0.045 credits per vCPU-hour and 0.015 per GiB-hour, constant 25% uses 0.625 credits. Thirty full seconds followed by 90 idle seconds use 0.90625 if the floor applies in each second. This model excludes extra time, retries, worker, storage, transfers and plan minimums. It does not read usage records.
3. Ten temporary directories start with copies of one compiled library. Replacing one leaves the original and nine copies unchanged. Editing source without rebuilding still returns 42. Recompiling changes the executable digest and returns 43. All directories share a local user, so this tests file selection only.
4. On glibc 2.36 a tiny program calls abort with an empty environment. It sets its own soft core limit within the hard limit. The test requires a plain local core filename with no PID suffix and checks those conditions before running the program. It copies the core, source and debug executable into a separate temporary directory and removes the job. It checks all three digests, ELF type and process notes before removing the report too. If the host routes cores elsewhere, skip this case by appending `Workload.test_short_job Workload.test_native Workload.test_billing_model` after the command's `python -IB -` and before redirection. Leave host settings alone.

Expect four passes on a compatible Linux engine. An unavailable core is a failed prerequisite for the crash check. No hosted image, CPU accounting, Android emulator or provider dump policy is tested. Use synthetic processes only. Real core files can contain credentials and private data.

Agent prompt: Run the local checks. Explain which rows need a human decision, which binary ran, and why a process peak cannot set the entire VM size.
