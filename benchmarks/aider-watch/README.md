# Does Aider see the next editor save?

Run this check on the filesystem where [Aider watches your checkout](https://aider.chat/docs/usage/watch.html). The editor may save a buffer by replacing the source file. Reading the new file proves the bytes arrived. Aider also needs a change event to collect the new instruction.

From the examples repository root, use Python 3.12 and a fresh virtual environment. The install downloads packages. The check itself runs offline.

```sh
python3.12 -m venv .venv-aider
.venv-aider/bin/python -m pip install aider-chat==0.86.2
.venv-aider/bin/python -I benchmarks/aider-watch/check.py
```

The check creates a temporary directory under the current directory and removes it on exit. It runs the [released watcher](https://github.com/Aider-AI/aider/blob/5dc9490bb35f9729ef2c95d00a19ccd30c26339c/aider/watch.py) with a local stand-in for the chat session. It checks the ignore filter and waits for an ignored probe event before each save. Each save happens once.

| Save to `src/shipping.py` | Expected result |
| --- | --- |
| Write `# AI` in place | Add the file to context without requesting an answer. |
| Replace the file with a buffer containing `# AI?` | Build a question about the 5000-cent cutoff. |
| Replace it again with `# AI!` | Request a boundary test at 5500 cents. Reject the stale 5000-cent context. |

`OK` means the watcher constructed both prompts. No model runs, no test is generated and no Floo resources are created.

## No events or a missed save

Repeat on the same filesystem with [watchfiles polling](https://watchfiles.helpmanual.io/api/watch/) enabled for this command.

```sh
WATCHFILES_FORCE_POLLING=true .venv-aider/bin/python -I benchmarks/aider-watch/check.py
```

If only polling passes, set `WATCHFILES_FORCE_POLLING=true` for the process running `aider --watch-files`. Polling reads the filesystem periodically and can miss intermediate saves. Keep the watcher running where the changed files are visible. For edits made while it was stopped, check the current diff before asking Aider to continue.

Both runs use a local writer. To check a remote editor or sync tool, verify its save reaches the checkout separately. This test does not exercise a hosted filesystem.
