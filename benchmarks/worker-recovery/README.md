# Recover an agent task after a worker exits

Run from the repository root on macOS or Linux with Git and [uv](https://docs.astral.sh/uv/). Setup downloads Python and packages if absent. The examples need no API credentials, remote model or hosted sandbox. Use only the supplied synthetic fixtures.

## Resume a personal shortlist with LangGraph

```bash
uv run --no-project --python 3.12 --with langgraph==1.3.6 --with langgraph-checkpoint-sqlite==3.2.0 python -I benchmarks/worker-recovery/shortlist.py
```

Expect three tests. The [first worker](shortlist.py) saves North and West at revision 2. It interrupts the graph before review, exits and loses its working directory. SQLite and a versioned JSON object survive outside that directory. A new Python process opens the same thread, checks the pending step and resumes with `Command(resume=2)`. It returns the two names. A second read uses the finished result. A repeated save fails the test.

A missing checkpoint, another reader, a stale revision and replaced bytes cannot satisfy the pending review. The reader identity is a fixture input. Authenticate it in your app and check access before resolving the thread. A thread ID grants no permission. This is a sequential local check with a simulated next day. For multiple workers, use a durable shared checkpointer and coordinate publication. A checkpoint alone does not deduplicate external writes.

See [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) and [persistence](https://docs.langchain.com/oss/python/langgraph/persistence).

## Review without running the draft

```bash
uv run --no-project --python 3.12 --with floo-sandbox==0.7.0 python -I benchmarks/worker-recovery/builds.py
```

[Three tests](builds.py) check different boundaries.

- The released Python filesystem client reads a known file from a mock session. Git runs on the caller and shows 42 changing to 43. A changed draft fails the digest check. No guest command is sent. This checks neither hosted VM attachment nor a complete repository diff.
- Ten logical jobs run in fresh temporary directories, up to four at once. A synthetic missing readiness marker makes job 7 exit 75 once. Only that job retries. Validate all ten results and retain both exit codes. This is a controller policy, not a reason to retry every failure.
- A local controller owns one shell. A reader process exits, the shell continues and a second reader sees the original PID and result 42. No hosted reconnect, process migration or recovery after a machine failure is exercised.

## Check an approval when the page still looks signed in

Install Chromium for Playwright once, then run the check.

```bash
uv run --no-project --python 3.12 --with playwright==1.58.0 python -m playwright install chromium
uv run --no-project --python 3.12 --with playwright==1.58.0 python -I benchmarks/worker-recovery/review.py
```

The [browser test](review.py) intercepts requests in local Chromium. The simulated service expires the existing session while the draft remains visible. Expect 401 for the expired or empty session, 403 for a different reader, 200 for the correct reader with a renewed session and 409 after the revision changes. The action checks eligibility only. No notification, purchase or other business write occurs. No cookies go into the progress record.

## Recover an embedded PDF image

```bash
uv run --no-project --python 3.12 --with pypdf==7.4.2 --with pillow==13.0.0 python -I benchmarks/worker-recovery/scans.py
```

[Two tests](scans.py) compare exact 24 by 18 RGB pixels. Two owners use the same revision number. A damaged transfer gets one retry from the verified original. A malformed original with a matching digest stops after one parse and requires a new revision. The test extracts a single embedded image. It does not render the page or recognize text.

## Score a notebook after its kernel exits

```bash
uv run --no-project --python 3.12 --with jupyter-client==8.10.0 --with ipykernel==7.4.0 --with nbformat==5.11.1 python -I benchmarks/worker-recovery/evaluate.py
```

[One test](evaluate.py) uses the [local IPC kernel](../kernel-replay/check.py) and a fixed, trusted notebook. The example ignores a saved output claiming a perfect score. It executes the approved linear rule on four feature rows and returns raw scores. The caller holds the labels. No answer file enters the job directory.

After shutdown the grader gets 3/4 at threshold 0 and 4/4 at threshold -1 on the same trace. These are two grading rules on toy data. The second score is not model improvement. Changed bytes, a different rule or input digest and repeated IDs fail validation. The local processes share a user and are unsuitable for untrusted code.

Agent prompt: Run the shortlist first. Show which state survived, when a new login is necessary and why a lost client response cannot authorize another write.

## Can a worker open a new child after a VM detaches?

Use uv from the repository root. Setup can download the pinned Python client.

```bash
uv run --no-project --python 3.12 benchmarks/worker-recovery/children.py
```

Expect six checks. The client distinguishes an omitted timeout, explicit `None` and 600 seconds. It sends requests for 2 vCPUs and 8 GiB without choosing the final VM size. Confirm the [size mapping](https://getfloo.com/docs/guides/sandbox-sizes#size-a-sandbox) before budgeting concurrent work.

The local controller reserves one of 16 places before creating each child. One pending create and 15 open children fill it. A verified copy of 42 followed by confirmed termination frees a place. Changed bytes fail verification. Losing the cleanup reply keeps the place reserved even when the copy succeeded.

The transport supplies synthetic replies. The controller keeps its ledger and archive in memory for this test. Persist both outside the worker in a real app. The example cannot observe hosted admission, attachment or charges.

## Can a replacement worker repeat a create after the first worker exits?

```bash
uv run --no-project --python 3.12 benchmarks/worker-recovery/handoff.py
```

Expect six local checks. The Python 0.7.0 client sees a scripted missing worker or lost reply. The app reserves the attempt before sending. A fresh connection sees the reservation even if the controller died before sending. Keep it unresolved until you have evidence.

The fixture uses one SQLite file per owner, episode, policy and input revision. A trusted coordinator supplies synthetic receipts. Retirement means both that the exact child ended and that no earlier result can still commit. A committed zero prevents another start. After retirement without a grade, two replacement workers compete and one wins. An old create reply arriving afterward cannot reopen the retired attempt.

This models a bounded retry of a pure calculation. Floo does not supply the fixture's receipt service. The test captures a named request separately to show what the client can serialize. A simulated response does not establish support for named children.
