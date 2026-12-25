# Reconcile two Excel files without pairing duplicate IDs

If two orders and three payments share an ID, a join produces six pairs. Send all five original rows to review. An analyst can filter by ID and find each amount in its source workbook.

## Run locally

In a fresh checkout of the examples repository, use Python 3.12 on macOS or Linux.

```sh
cd benchmarks/excel-exceptions
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -B check.py
.venv/bin/python -B check.py --sample
```

The install downloads public packages. The seven tests and sample run locally without credentials. The sample creates `Exceptions.xlsx` in the current directory and refuses to overwrite it. Expect seven source rows for four IDs.

| ID | Issue | Evidence |
| --- | --- | --- |
| D | Duplicate ID | Orders rows 3 and 4, Payments row 3. All three show 500 cents. |
| M | Amount mismatch | Orders row 5 shows 850 cents. Payments row 4 shows 800. |
| X | Missing payment | Orders row 6 shows zero cents. |
| Y | Missing order | Payments row 5 shows a refund of 25 cents. |

The matching ID `001` is absent. The tests also distinguish `07` from `7`, cover duplicates on both sides and check that a clean match returns just the headers.

## Use your own exports

Put the [worker](reconcile.py) and two small, trusted exports named `Orders.xlsx` and `Payments.xlsx` in a fresh directory. Run `python3 -I reconcile.py` there with the packages above installed in the active environment.

Each input has one worksheet named `Export`. Its first row contains `id` and `cents`. Use text IDs of 1 to 48 ASCII letters, digits, underscores or hyphens. Comparison is case sensitive. Use whole cents in one currency, with at most 15 digits. Blank IDs, numeric IDs, formulas and fractional cents fail the job. Each file may contain at most 10,000 data rows, 2 MiB compressed and 16 MiB of expanded entries. These limits belong to the example.

[openpyxl](https://openpyxl.readthedocs.io/en/stable/optimized.html) reads the exports. The worker groups rows by ID across both files. Duplicates take precedence over missing rows and amount differences. [XlsxWriter](https://xlsxwriter.readthedocs.io/worksheet.html#worksheet-write-string) writes IDs as text and amounts as numbers. Reopen the result before sending it to a reviewer.

## Return bytes to the caller

[collect](caller.py) takes a fresh Floo Agent Computer with Python and the parser and writer packages installed, plus two byte strings. The caller owns the lifecycle. Keep its Storage credentials outside the job. For a hosted run, request `block_network=True` at creation, use one fresh workspace per job and end the Agent Computer in a `finally` block. Hosted use consumes credits.

The caller writes the inputs and worker to `/work`, waits for an exit code of zero, checks the output size and reads the bytes. It rejects a short transfer, a wrong sheet name or different headers. These checks do not authenticate an untrusted workbook. The sample reopens the bytes after removing the job directory and compares every output row with the expected result.

[check.py](check.py) uses the Floo Python SDK filesystem methods with a local session and checks the command signature. A local subprocess runs the worker. This tests neither hosted execution nor outbound network isolation.
