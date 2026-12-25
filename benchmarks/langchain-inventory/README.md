# Can my agent still open the apps I saved yesterday?

An app called West disappears. A different app takes its name. Restore the original app IDs only after checking the current reader, org, saved revision and file digest. If an approved ID is absent, stop for review.

[The replay](check.py) starts a read-only MCP server on an ephemeral loopback port. It uses the real Python client and Streamable HTTP. The two apps, access decisions and approval record are synthetic. It needs no Floo account, model or hosted machine.

## Choose one client

Run from the repository root with [uv](https://docs.astral.sh/uv/). Setup downloads public packages. Each command uses an isolated environment. Keep the clients separate. The tested Floo package depends on MCP 1.x through the standalone adapter. The tested built-in adapter uses MCP 2.x through FastMCP.

For the published [Floo hosting toolkit](https://pypi.org/project/langchain-floo/0.1.0/), run

```bash
uv run --isolated --no-project --python 3.12 --with langchain-floo==0.1.0 --with mcp==1.30.0 --with uvicorn==0.58.0 python -I benchmarks/langchain-inventory/check.py
```

For [LangChain's built-in MCP adapter](https://docs.langchain.com/oss/python/migrate/langchain-mcp-adapters), run

```bash
uv run --isolated --no-project --python 3.12 --with 'langchain[mcp]==1.7.1' --with fastmcp==4.2.11 --with mcp==2.4.1 --with uvicorn==0.58.0 python -I benchmarks/langchain-inventory/check.py --native
```

Expect six passing tests per command. LangChain 1.7.1 warns that its built-in MCP API is in beta.

- The client selects only `list_apps`. Reordering visible results preserves the shortlist order. A changed file, reader, org, revision or app ID stops the restore.
- With 21 apps, one saved ID sits on page two. The caller reads both pages before returning names in the saved order. A short page, inconsistent page number, changed total, wrong page size or repeated ID stops the restore.
- Requesting an unavailable tool fails before any app action.

This example requests 20 apps per page and stops for review above 100 apps. Five pages is the example's budget. A paginated list can change between requests, even when the total stays the same. Before taking an action, check the app by ID with the signed-in reader's current grants. Filtering tools limits what an agent sees. The server must still authorize each call.

For worker restart and persisted state, run the [separate LangGraph replay](../worker-recovery/). For file upload and command execution, use the [Deep Agents sandbox check](../tool-receipt/deep-agents/).
