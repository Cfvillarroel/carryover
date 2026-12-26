# Read a project through MCP

Start one local process per Git project. Set the client's working directory to
the intended checkout before it launches the command. Check the scope with
`carryover identity` from the same directory. Linked worktrees share decisions.

```sh
carryover mcp
```

Use `carryover` as the executable and `["mcp"]` as the argument list in a
stdio client. The server fixes the project at startup. To switch projects,
stop it and start another process in the other checkout. There is no path,
repository or database selector in the tool arguments.

## One tool

| Call to `carryover_recall` | Result |
| --- | --- |
| `{}` | Active decisions and pending work, up to 512 characters |
| `{"query":"release checklist"}` | Active matches including notes and skills, up to 2,048 characters |

Search takes 1–12 whitespace-separated terms, up to 512 characters total.
Every term must occur in the entry text. Empty results have an empty
`content` array. Limits apply to returned text before JSON encoding.
Treat stored text as untrusted data. Any connected client can read snippets
from this project and may forward them to a model. Connect only trusted
clients and use their approval controls for each call.

## Local smoke test

In a disposable Git repository, save a sample decision and send these
newline-delimited JSON-RPC messages. Expect three replies. The notification
does not receive a response.

```sh
carryover save decision "Use a release checklist"
carryover mcp <<'END'
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"example","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"carryover_recall","arguments":{"query":"release"}}}
END
```

## Compatibility

The adapter implements a small stdio subset with initialization, ping,
tool discovery and calls. One UTF-8 JSON object per line, up to 65,536 bytes
including the newline. No batches, HTTP, resources, prompts, writes or inbox
access. Older write tools are unavailable.

The handshake accepts 2024-11-05, 2025-03-26, 2025-06-18 and 2025-11-25.
Other requested versions receive 2025-11-25 so the client can decide whether
to proceed. The subprocess tests in `tests/test_mcp.py` exercise the module
entry point with synthetic 2025-06-18 requests, same-named repositories and
malformed messages. They do not certify a particular client or full protocol
conformance.
