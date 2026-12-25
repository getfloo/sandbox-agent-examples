# Can a new Jupyter client see an unsaved edit?

A sales report totals 1000 cents on disk. An analyst corrects one sale by 250 cents in memory. Which total will the next question use?

From the repository root on macOS or Linux with Python 3.12, run the following commands. The install downloads packages. The check itself runs offline.

```sh
python3.12 -m venv .venv-kernel
.venv-kernel/bin/python -m pip install jupyter-client==8.10.0 ipykernel==7.4.0 pandas==3.1.2
.venv-kernel/bin/python -I benchmarks/kernel-replay/check.py
```

To leave the original kernel running for five minutes between the edit and the next client, run this variant after installing the packages.

```sh
WAIT_FIVE_MINUTES=1 .venv-kernel/bin/python -I benchmarks/kernel-replay/check.py
```

Expect one passing test. The new client checks the identity of the original DataFrame and its corrected total. [The replay](check.py) starts two real IPython kernels in turn using [Jupyter Client](https://jupyter-client.readthedocs.io/en/stable/api/jupyter_client.html). Each cell uses a new client. Local IPC sockets stay in a private temporary directory.

| Follow-up | Expected result |
| --- | --- |
| Reconnect to the running kernel | The DataFrame totals 1250 cents. |
| Start another kernel in the same directory | The variable is absent. |
| Read the CSV after checking its SHA-256 against the caller's saved digest | The saved rows total 1000 cents. |
| Replace the CSV with different valid rows | The digest check rejects the replacement. The loaded total stays at 1000. |

Keep the kernel alive for unsaved work. For a reproducible answer after a restart, save the corrected rows and record their digest outside the workspace before ending the kernel. A matching digest only checks the bytes against that trusted record.

The exercise shares a local directory between successive processes. It does not pause a VM, test hosted storage or recover a kernel after a host failure.
